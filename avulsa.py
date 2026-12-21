"""Revisão avulsa em memória. Candidatos por conta e data conforme D03."""
import unicodedata
from datetime import date
from secrets import token_hex

from catalogo import Componente
from competencia import Dados, Natureza, competencia
from contrato import diretiva, valido

OBRIGATORIOS = ("descricao", "valorCentavos", "data", "contaOuCartaoId")


def faltantes(campos):
    return [nome for nome in OBRIGATORIOS if nome not in campos]


class RevisaoAlterada(ValueError):
    """A nova prévia deve ser apresentada antes de aceitar a decisão."""


def normalizar(texto):
    base = unicodedata.normalize("NFD", texto.casefold())
    letras = (c for c in base if not unicodedata.combining(c))
    return " ".join("".join(c if c.isalnum() else " " for c in letras).split())


def buscar(livro, campos):
    if faltantes(campos) or not campos["valorCentavos"]:
        return {}
    dia = date.fromisoformat(campos["data"]).toordinal()
    inicio = date.fromordinal(max(1, dia - 3))
    fim = date.fromordinal(min(date.max.toordinal(), dia + 3))
    linhas = livro.db.execute("""
        SELECT chave, descricao, centavos FROM lancamentos
        WHERE conta=? AND natureza='despesa' AND transaction_date BETWEEN ? AND ?
        ORDER BY transaction_date, chave
    """, (campos["contaOuCartaoId"], inicio.isoformat(), fim.isoformat()))
    nome = normalizar(campos["descricao"])
    return {r["chave"]: livro.obter(r["chave"]) for r in linhas
            if r["centavos"] == campos["valorCentavos"] or
            (nome and normalizar(r["descricao"]) == nome)}


class RevisaoAvulsa:
    def __init__(self, interacao, sugestoes, candidatos=()):
        if not valido("Sugestoes", sugestoes) or not valido("texto", interacao):
            raise ValueError("Interação inválida")
        self.interacao = interacao
        self._sugestoes = sugestoes.copy()
        self._candidatos = dict(candidatos)
        self.versao = 0
        self._aberta = True
        self._automatica = False

    @classmethod
    def consultar(cls, livro, sugestoes, chaves=None, *, interacao=None):
        if chaves is None:
            revisao = cls(interacao or token_hex(16), sugestoes)
            revisao._automatica = True
            revisao._candidatos = buscar(livro, sugestoes)
            return revisao
        candidatos = {chave: livro.obter(chave) for chave in chaves}
        if any(item.dados.natureza != Natureza.DESPESA for item in candidatos.values()):
            raise ValueError("Candidato não é uma despesa")
        return cls(interacao or token_hex(16), sugestoes, candidatos)

    def _validar(self):
        if not self._aberta:
            raise ValueError("Revisão encerrada")

    def previa(self):
        self._validar()
        referencias = [
            dict(lancamentoId=chave, descricao=item.descricao.strip() or "Despesa sem descrição",
                 valorCentavos=item.dados.centavos, data=item.dados.transaction_date.isoformat())
            for chave, item in self._candidatos.items()
        ]
        return diretiva(Componente.CONFIRMACAO, interacaoId=self.interacao, versao=self.versao,
                        faltantes=faltantes(self._sugestoes), sugestoes=self._sugestoes.copy(),
                        possiveisDuplicados=referencias)

    def fechar(self):
        self._aberta = False
        self._sugestoes.clear()
        self._candidatos.clear()

    def confirmar(self, livro, decisao, criado, *, candidato=None, correcoes=None):
        self._validar()
        if decisao == "mesma":
            if not isinstance(candidato, str) or candidato not in self._candidatos or correcoes:
                raise ValueError("Escolha um candidato sem alterar o lançamento existente")
            if self._automatica:
                atuais = buscar(livro, self._sugestoes)
                if atuais != self._candidatos:
                    self.versao += 1
                    self._candidatos = atuais
                    raise RevisaoAlterada("Candidato alterado")
            if livro.obter(candidato) != self._candidatos[candidato]:
                raise ValueError("Candidato alterado. Atualize a revisão")
            chave = candidato
        elif decisao == "nova" and candidato is None:
            if correcoes is not None and not valido("Sugestoes", correcoes):
                raise ValueError("Correções inválidas")
            campos = self._sugestoes | (correcoes or {})
            if faltantes(campos) or not campos["valorCentavos"]:
                raise ValueError("Complete os campos e informe um valor positivo")
            if campos["contaOuCartaoId"] != "pix-local":
                raise ValueError("Conta sem modalidade definida")
            dia = date.fromisoformat(campos["data"])
            dados = Dados(Natureza.DESPESA, campos["valorCentavos"], dia, competencia(dia, "Pix"))
            chave = "entrada:" + self.interacao
            detalhes = {chave: (campos.get("categoriaId", ""), campos["descricao"])}
            with livro.db:
                livro.db.execute("BEGIN IMMEDIATE")
                if livro.db.execute("SELECT 1 FROM lancamentos WHERE chave=?", (chave,)).fetchone():
                    raise ValueError("Interação já gravada")
                if self._automatica:
                    atuais = buscar(livro, campos)
                    mudou = any(campos[k] != self._sugestoes.get(k) for k in OBRIGATORIOS)
                    if atuais != self._candidatos or (atuais and mudou):
                        self.versao += 1
                        self._sugestoes = campos
                        self._candidatos = atuais
                        raise RevisaoAlterada("Confira os candidatos atualizados")
                livro._inserir([(chave, dados)], criado, detalhes)
                livro.db.execute("UPDATE lancamentos SET conta=? WHERE chave=?",
                                 (campos["contaOuCartaoId"], chave))
        else:
            raise ValueError("Escolha mesma compra ou nova compra")
        self.fechar()
        return chave
