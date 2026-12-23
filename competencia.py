"""Competência civil e livro local de operações confirmadas em BRL."""
import sqlite3
import json
from enum import StrEnum
from calendar import monthrange
from dataclasses import asdict, dataclass, replace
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


def distancia_meses(a, b):
    return 12 * (int(a[:4]) - int(b[:4])) + int(a[5:]) - int(b[5:])


class Natureza(StrEnum):
    RECEITA = "receita"
    EMPRESTIMO = "emprestimo"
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

    categoria: str = ""
    descricao: str = ""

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
                    ('receita','despesa','transferencia','pagamento_fatura','tarifa','emprestimo')),
                centavos INTEGER NOT NULL CHECK (centavos >= 0),
                transaction_date TEXT NOT NULL,
                billing_month TEXT NOT NULL,
                created_at TEXT NOT NULL,
                valor_anterior INTEGER CHECK (valor_anterior >= 0),
                data_anterior TEXT,
                mes_anterior TEXT
            ) STRICT
        """)

        # SQLite exige reconstrução da tabela para ampliar o CHECK de natureza.
        esquema = self.db.execute("SELECT sql FROM sqlite_master WHERE name='lancamentos'").fetchone()[0]
        if "'emprestimo'" not in esquema:
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                novo = esquema.replace("lancamentos", "lancamentos_novos", 1).replace(
                    "'tarifa'", "'tarifa','emprestimo'", 1)
                self.db.execute(novo)
                self.db.execute("INSERT INTO lancamentos_novos SELECT * FROM lancamentos")
                self.db.execute("DROP VIEW IF EXISTS lancamentos_ativos")
                self.db.execute("DROP TABLE lancamentos")
                self.db.execute("ALTER TABLE lancamentos_novos RENAME TO lancamentos")
        colunas = {r["name"] for r in self.db.execute("PRAGMA table_info(lancamentos)")}
        for campo in ("categoria", "descricao", "conta"):
            if campo not in colunas:
                self.db.execute(f"ALTER TABLE lancamentos ADD COLUMN {campo} TEXT NOT NULL DEFAULT ''")
        self.db.executescript("""
            CREATE INDEX IF NOT EXISTS busca_despesa ON lancamentos(conta, natureza, transaction_date);
            CREATE TABLE IF NOT EXISTS origens_documento (
                chave TEXT PRIMARY KEY, conta TEXT NOT NULL, arquivo TEXT NOT NULL,
                dia INTEGER NOT NULL, descricao TEXT NOT NULL, valor INTEGER NOT NULL
            ) STRICT;
            CREATE TABLE IF NOT EXISTS encargos_documento (
                chave TEXT PRIMARY KEY REFERENCES lancamentos(chave),
                tipo TEXT NOT NULL CHECK(tipo IN ('tarifa','imposto','juros','multa')),
                restituicao INTEGER NOT NULL CHECK(restituicao IN (0,1))
            ) STRICT;
            CREATE TABLE IF NOT EXISTS dividas (
                id INTEGER PRIMARY KEY, nome TEXT NOT NULL, identidade TEXT NOT NULL UNIQUE,
                principal INTEGER NOT NULL CHECK(principal>0), condicoes TEXT NOT NULL,
                criado TEXT NOT NULL
            ) STRICT;
            CREATE TABLE IF NOT EXISTS entradas_divida (
                chave TEXT PRIMARY KEY REFERENCES lancamentos(chave),
                contrato INTEGER NOT NULL REFERENCES dividas(id), vinculado TEXT NOT NULL
            ) STRICT;
            CREATE TABLE IF NOT EXISTS pagamentos_divida (
                id INTEGER PRIMARY KEY, referencia TEXT NOT NULL UNIQUE,
                contrato INTEGER NOT NULL REFERENCES dividas(id), dia TEXT NOT NULL,
                amortizacao INTEGER NOT NULL CHECK(amortizacao>=0),
                juros INTEGER NOT NULL CHECK(juros>=0),
                encargos INTEGER NOT NULL CHECK(encargos>=0), criado TEXT NOT NULL,
                CHECK(amortizacao+juros+encargos>0)
            ) STRICT;
            CREATE INDEX IF NOT EXISTS historico_divida ON pagamentos_divida(contrato,dia,id);
            CREATE TABLE IF NOT EXISTS pagamentos (
                numero INTEGER PRIMARY KEY, chave TEXT UNIQUE NOT NULL REFERENCES lancamentos(chave),
                origem TEXT, cartao TEXT, fatura TEXT,
                saida TEXT UNIQUE REFERENCES origens_documento(chave),
                credito TEXT UNIQUE REFERENCES origens_documento(chave),
                CHECK(origem IS NOT NULL OR cartao IS NOT NULL)
            ) STRICT;
            CREATE TABLE IF NOT EXISTS auditoria_pagamentos (
                id INTEGER PRIMARY KEY, chave TEXT NOT NULL, acao TEXT NOT NULL,
                instante TEXT NOT NULL, estado TEXT NOT NULL
            ) STRICT;
            CREATE TABLE IF NOT EXISTS transferencias (
                saida TEXT PRIMARY KEY REFERENCES lancamentos(chave), destino TEXT NOT NULL,
                entrada TEXT UNIQUE REFERENCES lancamentos(chave), interno INTEGER NOT NULL CHECK(interno>0),
                tarifa TEXT UNIQUE REFERENCES lancamentos(chave), gerada INTEGER NOT NULL DEFAULT 0,
                versao TEXT NOT NULL
            ) STRICT;
            CREATE TABLE IF NOT EXISTS auditoria_transferencias (
                id INTEGER PRIMARY KEY, saida TEXT NOT NULL, acao TEXT NOT NULL,
                instante TEXT NOT NULL, antes TEXT NOT NULL, depois TEXT NOT NULL
            ) STRICT;
            CREATE TABLE IF NOT EXISTS conciliacoes (
                origem TEXT PRIMARY KEY REFERENCES origens_documento(chave),
                destino TEXT NOT NULL REFERENCES lancamentos(chave), envio INTEGER NOT NULL
            ) STRICT;
            CREATE INDEX IF NOT EXISTS por_documento ON origens_documento(conta, dia);
            CREATE TABLE IF NOT EXISTS entradas_automaticas (
                chave TEXT PRIMARY KEY REFERENCES lancamentos(chave),
                referencia TEXT UNIQUE NOT NULL, desfeita_em TEXT
            ) STRICT;
            CREATE VIEW IF NOT EXISTS lancamentos_ativos AS
                SELECT l.* FROM lancamentos l LEFT JOIN entradas_automaticas a ON a.chave=l.chave
                WHERE a.desfeita_em IS NULL;
            CREATE TABLE IF NOT EXISTS regras_categoria (
                conta TEXT NOT NULL, estabelecimento TEXT NOT NULL,
                categoria TEXT NOT NULL CHECK (length(trim(categoria)) > 0),
                automatica INTEGER NOT NULL DEFAULT 0 CHECK (automatica IN (0,1)),
                PRIMARY KEY (conta, estabelecimento)
            ) STRICT;
            CREATE TABLE IF NOT EXISTS parcelas (
                chave TEXT PRIMARY KEY, compra TEXT NOT NULL, posicao INTEGER NOT NULL,
                quantidade INTEGER NOT NULL, origem TEXT UNIQUE,
                UNIQUE(compra, posicao)
            ) STRICT;
            CREATE TABLE IF NOT EXISTS envios (id INTEGER PRIMARY KEY AUTOINCREMENT);
            CREATE TABLE IF NOT EXISTS auditoria (
                id INTEGER PRIMARY KEY, chave TEXT NOT NULL, envio INTEGER,
                evento TEXT NOT NULL, instante TEXT NOT NULL,
                antes TEXT NOT NULL, depois TEXT NOT NULL, ultimo_envio INTEGER NOT NULL
            ) STRICT;
            CREATE INDEX IF NOT EXISTS por_chave ON auditoria(chave,id);
        """)

    def novo_envio(self):
        with self.db:
            return self.db.execute("INSERT INTO envios DEFAULT VALUES").lastrowid

    def _registrar(self, chave, evento, envio, antes):
        def retrato(item):
            return json.dumps(asdict(item), default=str, ensure_ascii=False)

        depois = self.obter(chave)
        self.db.execute("""
            INSERT INTO auditoria(chave,evento,envio,instante,antes,depois,ultimo_envio)
            VALUES (?,?,?,?,?,?,(SELECT coalesce(max(id),0) FROM envios))
        """, (chave, evento, envio, datetime.now().astimezone().isoformat(),
              retrato(antes), retrato(depois)))
        return depois

    def historico(self, chave):
        return self.db.execute("SELECT * FROM auditoria WHERE chave=? ORDER BY id",
                               (chave,)).fetchall()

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

    def gravar_compra(self, compra, dados, quantidade, criado):
        from parcelas import parcelar

        if not isinstance(compra, str) or not compra.strip():
            raise ValueError("Identifique a compra")
        itens = parcelar(dados, quantidade)
        chaves = [f"parcela:{len(compra)}:{compra}:{i}" for i in range(1, quantidade + 1)]
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for i, chave in enumerate(chaves, 1):
                if self.destino(chave) != chave or self.db.execute(
                        "SELECT 1 FROM lancamentos WHERE chave=?", (chave,)).fetchone():
                    raise ValueError("Compra já registrada")
                self.db.execute("INSERT INTO parcelas VALUES (?,?,?,?,NULL)",
                                (chave, compra, i, quantidade))
            self._inserir(zip(chaves, itens), criado)
        return chaves

    def candidatas(self, mes=None):
        return self.db.execute("""
            SELECT chave, compra, posicao, quantidade, centavos, transaction_date, billing_month
            FROM parcelas JOIN lancamentos USING(chave)
            WHERE (? IS NULL OR billing_month=?) AND valor_anterior IS NULL
            ORDER BY compra, posicao
        """, (mes, mes)).fetchall()

    def destino(self, origem):
        linha = self.db.execute("""SELECT chave FROM parcelas WHERE origem=?
            UNION ALL SELECT destino FROM conciliacoes WHERE origem=?""", (origem, origem)).fetchone()
        return linha[0] if linha else origem

    def pagamentos_disponiveis(self, origem, cartao):
        conta, _, dia, _, valor = origem
        if valor >= 0:
            return ()
        lado, identidade = ("credito", "cartao") if cartao else ("saida", "origem")
        return tuple(tuple(r) for r in self.db.execute(f"""
            SELECT l.chave,l.natureza,l.centavos,l.transaction_date,
                   'Pagamento #' || p.numero || coalesce(' · fatura ' || p.fatura, '')
            FROM pagamentos p JOIN lancamentos_ativos l USING(chave)
            WHERE p.{lado} IS NULL AND (p.{identidade} IS NULL OR p.{identidade}=?)
              AND l.centavos=? AND l.transaction_date BETWEEN ? AND ?
            ORDER BY p.numero
        """, (conta, -valor, date.fromordinal(max(1, dia-3)).isoformat(),
              date.fromordinal(min(date.max.toordinal(), dia+3)).isoformat())))

    def correspondencias(self, origem, pagamentos=False, cartao=False):
        conta, arquivo, dia, descricao, valor = origem
        comuns = tuple(tuple(r) for r in self.db.execute("""
            SELECT DISTINCT l.chave, l.natureza, l.centavos, l.transaction_date, l.descricao
            FROM origens_documento o
            LEFT JOIN conciliacoes c ON c.origem=o.chave
            LEFT JOIN parcelas p ON p.origem=o.chave
            JOIN lancamentos_ativos l ON l.chave=coalesce(c.destino,p.chave,o.chave)
            WHERE o.arquivo!=? AND o.dia BETWEEN ? AND ? AND
                o.conta=? AND (o.descricao=? OR o.valor=?)
            ORDER BY l.chave
        """, (arquivo, dia-3, dia+3, conta, descricao, valor)))
        disponiveis = self.pagamentos_disponiveis(origem, cartao) if pagamentos else ()
        return comuns, disponiveis

    def auditar_pagamento(self, chave, acao, instante):
        estado = self.db.execute("SELECT * FROM pagamentos WHERE chave=?", (chave,)).fetchone()
        self.db.execute("""INSERT INTO auditoria_pagamentos(chave,acao,instante,estado)
                           VALUES (?,?,?,?)""", (chave, acao, instante.isoformat(), json.dumps(dict(estado))))

    def _registrar_lados(self, revisadas, criado):
        for chave, (pendencia, destino) in revisadas.items():
            pagamento = destino or chave
            if self.obter(pagamento).dados.natureza != Natureza.PAGAMENTO:
                continue
            conta = pendencia.origem[0]
            lado, identidade = ("credito", "cartao") if pendencia.cartao else ("saida", "origem")
            if destino:
                alterado = self.db.execute(f"""
                    UPDATE pagamentos SET {lado}=?, {identidade}=?
                    WHERE chave=? AND {lado} IS NULL AND ({identidade} IS NULL OR {identidade}=?)
                """, (chave, conta, destino, conta))
                if not alterado.rowcount:
                    raise ValueError("Este lado do pagamento já foi vinculado. Revise as linhas.")
            else:
                self.db.execute(f"INSERT INTO pagamentos(chave,{lado},{identidade}) VALUES (?,?,?)",
                                (chave, chave, conta))
            self.auditar_pagamento(pagamento, lado, criado)

    def tarifa_gerada(self, origem):
        conta, _, dia, _, valor = origem
        return self.db.execute("""
            SELECT 1 FROM transferencias t
            JOIN origens_documento o ON o.chave=t.saida
            JOIN lancamentos l ON l.chave=t.tarifa
            WHERE t.gerada=1 AND o.conta=? AND o.dia BETWEEN ? AND ?
              AND l.centavos=? LIMIT 1
        """, (conta, dia-3, dia+3, -valor)).fetchone() is not None

    def possivel_repeticao(self, origem):
        conta, arquivo, dia, descricao, valor = origem
        return self.db.execute("""
            SELECT 1 FROM origens_documento WHERE conta=? AND arquivo!=?
                AND dia BETWEEN ? AND ? AND (descricao=? OR valor=?) LIMIT 1
        """, (conta, arquivo, dia-3, dia+3, descricao, valor)).fetchone() is not None

    def gravar_aceitos(self, linhas, created_at, *, detalhes=None, vinculos=(), envio=None,
                       origens=None, revisadas=None, encargos=None):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            revisadas = revisadas or {}
            for chave, (pendencia, destino) in revisadas.items():
                pagamentos = Natureza.PAGAMENTO.value in pendencia.opcoes
                if (self.correspondencias(pendencia.origem, pagamentos, pendencia.cartao) != pendencia.candidatos
                        or self.db.execute("SELECT 1 FROM origens_documento WHERE chave=?", (chave,)).fetchone()):
                    raise ValueError("Os registros mudaram. Atualize a revisão.")
            if origens:
                for chave, origem in origens.items():
                    if chave not in revisadas and self.possivel_repeticao(origem):
                        raise ValueError("Outra importação foi confirmada. Reabra a prévia")
                    self.db.execute("INSERT OR IGNORE INTO origens_documento VALUES (?,?,?,?,?,?)",
                                    (chave, *origem))
            for chave, (_, destino) in revisadas.items():
                if destino:
                    self.db.execute("INSERT INTO conciliacoes VALUES (?,?,?)", (chave, destino, envio))
            linhas = list(linhas)
            for chave, dados in linhas:
                if (origens and chave in origens and isinstance(dados, Dados) and dados.natureza == Natureza.TARIFA
                        and self.tarifa_gerada(origens[chave])):
                    raise ValueError("Tarifa já gerada na transferência. Revise o vínculo.")
            self._inserir(linhas, created_at, detalhes)
            self._registrar_lados(revisadas, created_at)
            for chave, (tipo, restituicao) in (encargos or {}).items():
                self.db.execute("INSERT OR IGNORE INTO encargos_documento VALUES (?,?,?)",
                                (chave, tipo, restituicao))
            for origem, chave, provisoria, dados in vinculos:
                if self.destino(origem) != origem or self.db.execute(
                        "SELECT 1 FROM lancamentos WHERE chave=?", (origem,)).fetchone():
                    raise ValueError("Cobrança já registrada")
                item = self.obter(chave)
                if (item.anterior is not None or item.dados != provisoria
                        or abs(distancia_meses(dados.billing_month, provisoria.billing_month)) > 1):
                    raise ValueError("Parcela alterada. Atualize a revisão")
                if not self.db.execute("UPDATE parcelas SET origem=? WHERE chave=? AND origem IS NULL",
                                       (origem, chave)).rowcount:
                    raise ValueError("Parcela indisponível")
                confirmado = self._confirmar(chave, dados, envio)
                if detalhes is not None:
                    categoria, descricao = detalhes[origem]
                    self.db.execute("UPDATE lancamentos SET categoria=?, descricao=? WHERE chave=?",
                                    (categoria, confirmado.descricao or descricao, chave))
                    self._registrar(chave, "edicao", envio, confirmado)

    def _inserir(self, linhas, created_at, detalhes=None):
        if not isinstance(created_at, datetime):
            raise ValueError("Carimbo inválido")
        for chave, dados in linhas:
            if not chave or not isinstance(dados, Dados):
                raise ValueError("Linha sem identificação ou pendente de revisão")
            if self.destino(chave) != chave:
                raise ValueError("Cobrança já vinculada")
            categoria, descricao = detalhes[chave] if detalhes is not None else ("", "")
            cursor = self.db.execute("""
                INSERT INTO lancamentos
                (chave,natureza,centavos,transaction_date,billing_month,created_at,categoria,descricao)
                VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(chave) DO NOTHING
            """, (chave, dados.natureza.value, dados.centavos,
                  dados.transaction_date.isoformat(), dados.billing_month,
                  created_at.isoformat(), categoria, descricao))
            if not cursor.rowcount and self.obter(chave).dados != dados:
                raise ValueError("Conflito de lançamento exige revisão")
    def obter(self, chave):
        r = self.db.execute("SELECT * FROM lancamentos_ativos WHERE chave=?", (chave,)).fetchone()
        if not r:
            raise KeyError(chave)
        natureza = Natureza(r["natureza"])
        atual = Dados(natureza, r["centavos"], date.fromisoformat(r["transaction_date"]),
                      r["billing_month"])
        anterior = None
        if r["valor_anterior"] is not None:
            anterior = Dados(natureza, r["valor_anterior"], date.fromisoformat(r["data_anterior"]),
                             r["mes_anterior"])
        return Lancamento(atual, datetime.fromisoformat(r["created_at"]), anterior,
                          r["categoria"], r["descricao"])

    def validar_envio(self, chave, envio):
        if type(envio) is not int or not self.db.execute(
                "SELECT 1 FROM envios WHERE id=?", (envio,)).fetchone():
            raise ValueError("Envio desconhecido")
        limite = self.db.execute("""
            SELECT max(ultimo_envio) FROM auditoria WHERE chave=? AND evento='reversao'
        """, (chave,)).fetchone()[0]
        if limite is not None and envio <= limite:
            raise ValueError("Novo vínculo exige reenvio")

    def confirmar(self, chave, oficial, envio):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            return self._confirmar(chave, oficial, envio)

    def _confirmar(self, chave, oficial, envio):
        item = self.obter(chave)
        self.validar_envio(chave, envio)
        confirmado = item.confirmar(oficial)
        if confirmado is not item:
            self.db.execute("""
                UPDATE lancamentos SET valor_anterior=centavos,
                data_anterior=transaction_date, mes_anterior=billing_month,
                centavos=?, transaction_date=?, billing_month=? WHERE chave=?
            """, (oficial.centavos, oficial.transaction_date.isoformat(),
                  oficial.billing_month, chave))
            return self._registrar(chave, "confirmacao", envio, item)
        return confirmado
    def editar(self, chave, **campos):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            item = self.obter(chave)
            if not campos or campos.keys() - {"categoria", "descricao"} or any(
                    type(v) is not str for v in campos.values()):
                raise ValueError("Edite somente categoria e descrição")
            novo = replace(item, **campos)
            self.db.execute("UPDATE lancamentos SET categoria=?, descricao=? WHERE chave=?",
                            (novo.categoria, novo.descricao, chave))
            return self._registrar(chave, "edicao", self._vinculo(chave), item)

    def _vinculo(self, chave):
        r = self.db.execute("""
            SELECT evento,envio FROM auditoria WHERE chave=? AND evento!='edicao'
            ORDER BY id DESC LIMIT 1
        """, (chave,)).fetchone()
        return r["envio"] if r and r["evento"] == "confirmacao" else None

    def desfazer(self, chave):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            item = self.obter(chave)
            if item.anterior is None:
                raise ValueError("Sem vínculo ativo")
            envio = self._vinculo(chave)
            self.db.execute("DELETE FROM origens_documento WHERE chave IN (SELECT origem FROM parcelas WHERE chave=?)",
                            (chave,))
            self.db.execute("UPDATE parcelas SET origem=NULL WHERE chave=?", (chave,))
            self.db.execute("""
                UPDATE lancamentos SET centavos=valor_anterior,
                    transaction_date=data_anterior, billing_month=mes_anterior,
                    valor_anterior=NULL, data_anterior=NULL, mes_anterior=NULL
                WHERE chave=?
            """, (chave,))
            return self._registrar(chave, "reversao", envio, item)

    def desfazer_entrada(self, interacao, referencia):
        chave = "entrada:" + interacao
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            linha = self.db.execute("""
                SELECT desfeita_em FROM entradas_automaticas WHERE chave=? AND referencia=?
            """, (chave, referencia)).fetchone()
            if linha is None:
                raise ValueError("Referência inválida")
            if linha["desfeita_em"] is not None:
                return
            item = self.obter(chave)
            if item.anterior is not None or self.historico(chave):
                raise ValueError("Despesa alterada após a gravação")
            self.db.execute("UPDATE entradas_automaticas SET desfeita_em=? WHERE chave=?",
                            (datetime.now().astimezone().isoformat(), chave))

    def _totais(self, mes):
        receitas = despesas = quantidade = 0
        # Uma única leitura evita misturar estados antes e depois de um lote.
        for natureza, valor in self.db.execute(
            "SELECT natureza, centavos FROM lancamentos_ativos WHERE billing_month=?", (mes,)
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
