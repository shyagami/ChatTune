"""Interpretação local por vizinho mais próximo com trigramas e peso IDF."""
from collections import Counter
import json
from math import log, sqrt
from pathlib import Path

from jsonschema import Draft202012Validator

from avulsa import normalizar
from contrato import valido

SCHEMA = json.loads(Path(__file__).with_name("documento.schema.json").read_text())
VALIDADOR = Draft202012Validator(SCHEMA)


def atributos(texto):
    palavras = normalizar(texto[:300]).split()
    termos = set(palavras)
    for palavra in palavras:
        p = "^" + palavra + "$"
        termos.update("#" + p[i:i+3] for i in range(len(p)-2))
    return termos


class Vizinho:
    """Modelo supervisionado pequeno. Não aprende nem persiste arquivos de usuários."""
    def __init__(self, exemplos):
        treino = [(classe, atributos(s)) for classe, frases in exemplos.items() for s in frases]
        frequencias = Counter(t for _, termos in treino for t in termos)
        self.pesos = {t: (1 + log((1+len(treino))/(1+n)))**2 for t,n in frequencias.items()}
        self.treino = [(classe, termos, sqrt(self.peso(termos))) for classe, termos in treino]

    def peso(self, termos):
        return sum(self.pesos.get(t, 4) for t in sorted(termos))

    def prever(self, texto, minimo):
        termos = atributos(texto)
        norma = sqrt(self.peso(termos))
        if not norma:
            return None
        notas = {}
        for classe, amostra, tamanho in self.treino:
            similaridade = self.peso(termos & amostra) / (norma * tamanho)
            notas[classe] = max(notas.get(classe, 0), similaridade)
        primeira, segunda = sorted(notas, key=notas.get, reverse=True)[:2]
        if notas[primeira] >= minimo and notas[primeira]-notas[segunda] >= 0.12:
            return primeira
        return None


COLUNAS = Vizinho({
    "data": ["data da transação", "data de movimentação", "dia da operação", "dt lançamento",
             "transaction date", "posted date", "booking date", "purchase date"],
    "descricao": ["nome do estabelecimento", "detalhes da operação", "histórico da transação",
                  "descrição do movimento", "merchant name", "transaction description", "payee"],
    "valor": ["valor da operação", "valor da transação", "valor em reais", "montante",
              "transaction amount", "amount brl", "net amount", "total em reais"],
    "ignorar": ["saldo disponível", "saldo anterior", "saldo", "balance", "running balance",
                "data de vencimento", "saldo em reais", "limite disponível", "account number"]
})
NATUREZAS = Vizinho({
    "estorno": ["estorno de compra", "reembolso de compra", "compra cancelada", "refund", "chargeback"],
    "transferencia": ["transferência bancária", "transferência entre contas", "pix entre contas",
                      "transferência de mesma titularidade", "internal transfer"],
    "pagamento_fatura": ["pagamento da fatura", "pagamento de cartão", "pagamento recebido",
                         "pgto fatura", "credit card payment"],
    "tarifa": ["tarifa bancária", "tarifa de manutenção", "pacote de serviços", "anuidade cartão"],
    "despesa": ["compra no débito", "compra no crédito", "compra nacional", "compra com cartão"],
    "receita": ["crédito de salário", "salário mensal", "depósito de salário"]
})


def sugerir_colunas(titulos):
    if not 3 <= len(titulos) <= 64:
        return None
    papeis = [COLUNAS.prever(t, 0.63) for t in titulos]
    for i, titulo in enumerate(titulos):
        if titulo in ("data", "date"):
            papeis[i] = "data"
        if titulo in ("descricao", "title", "historico", "estabelecimento"):
            papeis[i] = "descricao"
        if titulo in ("valor", "amount", "valor r"):
            papeis[i] = "valor"
        if set(titulo.split()) & {"saldo", "balance", "limite", "vencimento"}:
            papeis[i] = "ignorar"
    alvo = ("data", "descricao", "valor")
    if all(papeis.count(k) == 1 for k in alvo):
        return tuple(papeis.index(k) for k in alvo)
    return None


def interpretar_json(evidencias):
    doc = json.loads(evidencias)
    for movimento in doc["movimentos"]:
        movimento["naturezaSugerida"] = NATUREZAS.prever(movimento["descricao"], 0.65)
    return json.dumps(doc, ensure_ascii=False, allow_nan=False)


def _sem_repeticao(pares):
    objeto = dict(pares)
    if len(objeto) != len(pares):
        raise ValueError("Chaves repetidas")
    return objeto


def validar_json(resposta, contexto, registros):
    """Compare com evidências locais antes de entregar qualquer linha à revisão."""
    def rejeitar_decimal(_):
        raise ValueError("Números devem ser inteiros")
    doc = json.loads(resposta, object_pairs_hook=_sem_repeticao, parse_float=rejeitar_decimal,
                     parse_constant=rejeitar_decimal)
    if not VALIDADOR.is_valid(doc):
        raise ValueError("Documento fora do contrato")
    if any(doc[k] != v for k,v in contexto.items()) or len(doc["movimentos"]) != len(registros):
        raise ValueError("Origem ou contagem divergente")
    for linha, fonte in zip(doc["movimentos"], registros, strict=True):
        if (not valido("data", linha["data"]) or not valido("mes", linha["competencia"])
                or any(type(linha[k]) is not type(v) or linha[k] != v for k,v in fonte.items())):
            raise ValueError("Dados divergentes da leitura local")
    resumo = doc["resumoFatura"]
    if resumo is not None:
        total = resumo["anteriorCentavos"] - sum(r["valorCentavos"] for r in doc["movimentos"])
        if doc["tipo"] != "fatura" or total != resumo["totalPagarCentavos"]:
            raise ValueError("Total de fatura divergente")
    return doc
