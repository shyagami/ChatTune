"""Revisão avulsa em memória. Candidatos por conta e data conforme D03."""
import re
import unicodedata
from datetime import date, datetime
from secrets import token_hex

from catalogo import Componente
from competencia import Dados, Natureza, competencia
from contrato import diretiva, valido

OBRIGATORIOS = ("descricao", "valorCentavos", "data", "contaOuCartaoId")


def ler_texto_pix(texto):
    """Somente os quatro campos literais autorizam o caminho rápido."""
    if not valido("texto", texto):
        raise ValueError("Texto obrigatório")
    partes = [p.strip() for p in texto.split("|")]
    if len(partes) != 4:
        return {}
    nome, valor, dia, conta = partes
    campos = {}
    if normalizar(nome):
        campos["descricao"] = nome
    total = re.fullmatch(r"(?:R\$ *)?([0-9]+|[0-9]{1,3}(?:[.][0-9]{3})+),([0-9]{2})", valor)
    if total:
        digitos = (total[1].replace(".", "") + total[2]).lstrip("0") or "0"
        centavos = int(digitos) if len(digitos) <= 16 else None
        if valido("inteiro", centavos):
            campos["valorCentavos"] = centavos
    if re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", dia):
        try:
            campos["data"] = datetime.strptime(dia, "%d/%m/%Y").date().isoformat()
        except ValueError:
            pass
    if conta.casefold() == "pix":
        campos["contaOuCartaoId"] = "pix-local"
    return campos


def faltantes(campos):
    return [nome for nome in OBRIGATORIOS if nome not in campos]


class RevisaoAlterada(ValueError):
    """A nova prévia deve ser apresentada antes de aceitar a decisão."""


def normalizar(texto):
    base = unicodedata.normalize("NFD", texto.casefold())
    letras = (c for c in base if not unicodedata.combining(c))
    return " ".join("".join(c if c.isalnum() else " " for c in letras).split())


def chave_regra(campos):
    return campos.get("contaOuCartaoId", ""), normalizar(campos.get("descricao", ""))


def consultar_regra(livro, campos):
    conta, nome = chave_regra(campos)
    if not conta or not nome:
        return None
    linha = livro.db.execute("""
        SELECT categoria, automatica FROM regras_categoria
        WHERE conta=? AND estabelecimento=?
    """, (conta, nome)).fetchone()
    return tuple(linha) if linha else None


def aplicar_regra(livro, campos, acao):
    conta, nome = chave_regra(campos)
    if acao == "manter":
        return
    if not nome:
        raise ValueError("Informe o estabelecimento")
    if acao == "desativar":
        livro.db.execute("DELETE FROM regras_categoria WHERE conta=? AND estabelecimento=?",
                         (conta, nome))
    elif acao in ("atualizar", "automatizar") and campos.get("categoriaId"):
        livro.db.execute("""
            INSERT INTO regras_categoria (conta, estabelecimento, categoria, automatica) VALUES (?,?,?,?)
            ON CONFLICT(conta, estabelecimento) DO UPDATE SET categoria=excluded.categoria,
                automatica=excluded.automatica
        """, (conta, nome, campos["categoriaId"], acao == "automatizar"))
    else:
        raise ValueError("Informe uma categoria para a regra")


def buscar(livro, campos):
    if faltantes(campos) or not campos["valorCentavos"]:
        return {}
    dia = date.fromisoformat(campos["data"]).toordinal()
    inicio = date.fromordinal(max(1, dia - 3))
    fim = date.fromordinal(min(date.max.toordinal(), dia + 3))
    linhas = livro.db.execute("""
        SELECT chave, descricao, centavos FROM lancamentos_ativos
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
        self._regra = None

    @classmethod
    def consultar(cls, livro, sugestoes, chaves=None, *, interacao=None):
        revisao = cls(interacao or token_hex(16), sugestoes)
        revisao._automatica = chaves is None
        if chaves is None:
            revisao._candidatos = buscar(livro, sugestoes)
        else:
            revisao._candidatos = {chave: livro.obter(chave) for chave in chaves}
            if any(item.dados.natureza != Natureza.DESPESA for item in revisao._candidatos.values()):
                raise ValueError("Candidato não é uma despesa")
        revisao._regra = consultar_regra(livro, sugestoes)
        return revisao

    @property
    def permite_automacao(self):
        return bool(self._regra and self._regra[1] and not self._candidatos
                    and self._sugestoes.get("categoriaId", self._regra[0]) == self._regra[0])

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
        sugestoes = self._sugestoes.copy()
        extras = {}
        if self._regra:
            sugestoes.setdefault("categoriaId", self._regra[0])
            extras["categoriaRegra"] = self._regra[0]
            extras["regraAutomatica"] = bool(self._regra[1])
        return diretiva(Componente.CONFIRMACAO, interacaoId=self.interacao, versao=self.versao,
                        faltantes=faltantes(self._sugestoes), sugestoes=sugestoes, **extras,
                        possiveisDuplicados=referencias)

    def fechar(self):
        self._aberta = False
        self._sugestoes.clear()
        self._candidatos.clear()

    def confirmar(self, livro, decisao, criado, *, candidato=None, correcoes=None, regra="manter", referencia=None):
        self._validar()
        if referencia is not None and (not self.permite_automacao or decisao != "nova"
                or correcoes is not None or regra != "manter" or not valido("texto", referencia)):
            raise ValueError("Automação não autorizada")
        if regra not in ("manter", "atualizar", "automatizar", "desativar") or (decisao != "nova" and regra != "manter"):
            raise ValueError("Ação de categoria inválida")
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
            with livro.db:
                livro.db.execute("BEGIN IMMEDIATE")
                if livro.db.execute("SELECT 1 FROM lancamentos WHERE chave=?", (chave,)).fetchone():
                    raise ValueError("Interação já gravada")
                atuais = buscar(livro, campos) if self._automatica else self._candidatos
                mudou = any(campos[k] != self._sugestoes.get(k) for k in OBRIGATORIOS)
                vigente = consultar_regra(livro, campos)
                mudou_nome = chave_regra(campos) != chave_regra(self._sugestoes)
                if (atuais != self._candidatos or (self._automatica and atuais and mudou)
                        or vigente != self._regra or (mudou_nome and self._regra)):
                    if self._regra and campos.get("categoriaId") == self._regra[0]:
                        campos.pop("categoriaId")
                    self.versao += 1
                    self._sugestoes = campos
                    self._candidatos = atuais
                    self._regra = vigente
                    raise RevisaoAlterada("Confira os candidatos e a categoria atualizados")
                if regra == "desativar" and not vigente:
                    raise ValueError("Não existe regra ativa")
                if vigente:
                    campos.setdefault("categoriaId", vigente[0])
                categoria = campos.get("categoriaId", "").strip()
                if categoria:
                    campos["categoriaId"] = categoria
                detalhes = {chave: (categoria, campos["descricao"])}
                aplicar_regra(livro, campos, regra)
                livro._inserir([(chave, dados)], criado, detalhes)
                livro.db.execute("UPDATE lancamentos SET conta=? WHERE chave=?",
                                 (campos["contaOuCartaoId"], chave))
                if referencia is not None:
                    livro.db.execute("INSERT INTO entradas_automaticas (chave, referencia) VALUES (?,?)",
                                     (chave, referencia))
        else:
            raise ValueError("Escolha mesma compra ou nova compra")
        self.fechar()
        return chave
