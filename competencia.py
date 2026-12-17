"""Competência civil e livro local de operações confirmadas em BRL."""
import sqlite3
from enum import StrEnum
from calendar import monthrange
from dataclasses import dataclass, replace
from datetime import date, datetime


def competencia(transaction_date: date, meio: str, closing_day: int | None = None) -> str:
    if type(transaction_date) is not date:
        raise ValueError("Informe a data civil")
    ano, mes, dia = transaction_date.timetuple()[:3]
    if meio == "credito":
        if type(closing_day) is not int or not 1 <= closing_day <= 31:
            raise ValueError("Fechamento inválido")
        if dia >= min(closing_day, monthrange(ano, mes)[1]):
            ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    elif meio not in ("debito", "Pix"):
        raise ValueError("Modalidade desconhecida")
    return f"{ano:04}-{mes:02}"


class Natureza(StrEnum):
    RECEITA = "receita"
    DESPESA = "despesa"
    TRANSFERENCIA = "transferencia"
    PAGAMENTO = "pagamento_fatura"
    TARIFA = "tarifa"


@dataclass(frozen=True)
class Dados:
    natureza: Natureza
    centavos: int
    transaction_date: date
    billing_month: str

    def __post_init__(self):
        if not isinstance(self.natureza, Natureza):
            raise ValueError("Natureza obrigatória")
        if type(self.centavos) is not int or self.centavos < 0 or type(self.transaction_date) is not date:
            raise ValueError("Centavos inteiros não negativos e data civil obrigatórios")
        if not isinstance(self.billing_month, str) or len(self.billing_month) != 7:
            raise ValueError("Competência inválida")
        inicio = date.fromisoformat(self.billing_month + "-01")
        if inicio.isoformat()[:7] != self.billing_month:
            raise ValueError("Competência inválida")


@dataclass(frozen=True)
class Lancamento:
    dados: Dados
    created_at: datetime
    anterior: Dados | None = None

    def confirmar(self, oficial: Dados):
        if not isinstance(oficial, Dados):
            raise ValueError("Dados oficiais ausentes")
        if oficial.natureza != self.dados.natureza:
            raise ValueError("Natureza divergente exige revisão")
        if self.anterior is not None:
            if oficial == self.dados:
                return self
            raise ValueError("Desfaça o vínculo antes de alterar")
        return replace(self, dados=oficial, anterior=self.dados)


@dataclass(frozen=True)
class Relatorio:
    receitas: int
    despesas: int

    def exibir(self):
        def brl(valor):
            return f"R$ {valor // 100},{valor % 100:02}"
        return f"Receitas: {brl(self.receitas)} | Despesas: {brl(self.despesas)}"


class Livro:
    """Adaptador SQLite de referência. Apenas lançamentos aceitos entram no livro."""

    def __init__(self, arquivo=":memory:"):
        self.db = sqlite3.connect(arquivo, isolation_level="IMMEDIATE")
        self.db.row_factory = sqlite3.Row
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS lancamentos (
                chave TEXT PRIMARY KEY,
                natureza TEXT NOT NULL CHECK (natureza IN
                    ('receita','despesa','transferencia','pagamento_fatura','tarifa')),
                centavos INTEGER NOT NULL CHECK (centavos >= 0),
                transaction_date TEXT NOT NULL,
                billing_month TEXT NOT NULL,
                created_at TEXT NOT NULL,
                valor_anterior INTEGER CHECK (valor_anterior >= 0),
                data_anterior TEXT,
                mes_anterior TEXT
            ) STRICT
        """)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.db.close()

    def incluir(self, natureza, chave, centavos, transaction_date, meio, created_at,
                closing_day=None):
        faltam = [nome for nome, valor in (("transaction_date", transaction_date),
                                           ("centavos", centavos)) if valor is None]
        if faltam:
            raise ValueError(", ".join(faltam))
        mes = competencia(transaction_date, meio, closing_day)
        dados = Dados(natureza, centavos, transaction_date, mes)
        self.gravar_aceitos([(chave, dados)], created_at)
        return self.obter(chave)

    def gravar_aceitos(self, linhas, created_at):
        if not isinstance(created_at, datetime):
            raise ValueError("Carimbo inválido")
        with self.db:
            for chave, dados in linhas:
                if not chave or not isinstance(dados, Dados):
                    raise ValueError("Linha sem identificação ou pendente de revisão")
                cursor = self.db.execute("""
                    INSERT INTO lancamentos
                    (chave,natureza,centavos,transaction_date,billing_month,created_at)
                    VALUES (?,?,?,?,?,?) ON CONFLICT(chave) DO NOTHING
                """, (chave, dados.natureza.value, dados.centavos,
                      dados.transaction_date.isoformat(), dados.billing_month,
                      created_at.isoformat()))
                if not cursor.rowcount and self.obter(chave).dados != dados:
                    raise ValueError("Conflito de lançamento exige revisão")

    def obter(self, chave):
        r = self.db.execute("SELECT * FROM lancamentos WHERE chave=?", (chave,)).fetchone()
        if not r:
            raise KeyError(chave)
        natureza = Natureza(r["natureza"])
        atual = Dados(natureza, r["centavos"], date.fromisoformat(r["transaction_date"]),
                      r["billing_month"])
        anterior = None
        if r["valor_anterior"] is not None:
            anterior = Dados(natureza, r["valor_anterior"], date.fromisoformat(r["data_anterior"]),
                             r["mes_anterior"])
        return Lancamento(atual, datetime.fromisoformat(r["created_at"]), anterior)

    def confirmar(self, chave, oficial):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            item = self.obter(chave)
            confirmado = item.confirmar(oficial)
            if confirmado is not item:
                self.db.execute("""
                    UPDATE lancamentos SET valor_anterior=centavos,
                    data_anterior=transaction_date, mes_anterior=billing_month,
                    centavos=?, transaction_date=?, billing_month=? WHERE chave=?
                """, (oficial.centavos, oficial.transaction_date.isoformat(),
                      oficial.billing_month, chave))
            return confirmado

    def _totais(self, mes):
        receitas = despesas = quantidade = 0
        # Uma única leitura evita misturar estados antes e depois de um lote.
        for natureza, valor in self.db.execute(
            "SELECT natureza, centavos FROM lancamentos WHERE billing_month=?", (mes,)
        ):
            if natureza == Natureza.RECEITA:
                receitas += valor
            elif natureza in (Natureza.DESPESA, Natureza.TARIFA):
                despesas += valor
                quantidade += 1
        return Relatorio(receitas, despesas), quantidade

    def resumo(self, mes):
        totais, quantidade = self._totais(mes)
        return totais.despesas, quantidade

    def relatorio(self, mes):
        return self._totais(mes)[0]
