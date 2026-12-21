"""Revisão avulsa em memória. A seleção de candidatos cabe ao chamador."""
from datetime import date
from secrets import token_hex

from catalogo import Componente
from competencia import Dados, Natureza, competencia
from contrato import diretiva, valido

OBRIGATORIOS = ("descricao", "valorCentavos", "data", "contaOuCartaoId")


def faltantes(campos):
    return [nome for nome in OBRIGATORIOS if nome not in campos]


class RevisaoAvulsa:
    def __init__(self, interacao, sugestoes, candidatos=()):
        if not valido("Sugestoes", sugestoes) or not valido("texto", interacao):
            raise ValueError("Interação inválida")
        self.interacao = interacao
        self._sugestoes = sugestoes.copy()
        self._candidatos = dict(candidatos)
        self._aberta = True

    @classmethod
    def consultar(cls, livro, sugestoes, chaves):
        candidatos = {chave: livro.obter(chave) for chave in chaves}
        if any(item.dados.natureza != Natureza.DESPESA for item in candidatos.values()):
            raise ValueError("Candidato não é uma despesa")
        return cls(token_hex(16), sugestoes, candidatos)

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
        return diretiva(Componente.CONFIRMACAO, interacaoId=self.interacao,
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
            livro.gravar_aceitos([(chave, dados)], criado, detalhes=detalhes)
        else:
            raise ValueError("Escolha mesma compra ou nova compra")
        self.fechar()
        return chave
