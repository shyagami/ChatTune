"""Interpretação local dos campos monetários de linhas OFX e CSV."""
import re
from dataclasses import dataclass
from datetime import date
from enum import Enum

from competencia import Dados, Natureza


class Formato(Enum):
    OFX = "OFX"
    CSV_EXTRATO = "CSV com saídas negativas"
    CSV_FATURA = "CSV com compras positivas"


@dataclass(frozen=True)
class Revisao:
    motivo: str


def interpretar(formato: Formato, campos: dict[str, str], data: date,
                mes: str) -> Dados | Revisao:
    """Recebe campos extraídos e competência resolvida. Não confirma a linha."""
    if not isinstance(formato, Formato):
        return Revisao("Convenção de origem desconhecida")
    ofx = formato is Formato.OFX
    for campo in ("MEMO", "NAME", "TRNTYPE", "descricao", "descrição", "natureza"):
        texto = campos.get(campo)
        if isinstance(texto, str) and re.search(
                r"\b(?:estornos?|estornad[oa]s?|refund|reversal)\b", texto, re.I):
            return Revisao("Possível estorno")
    valor = campos.get("TRNAMT" if ofx else "valor")
    tipo = campos.get("TRNTYPE" if ofx else "natureza", "")
    if not isinstance(valor, str) or not isinstance(tipo, str):
        return Revisao("Valor ou natureza inválidos")
    partes = re.fullmatch(r"([+-]?)([0-9]+)(?:([.,])([0-9]{1,2}))?", valor.strip())
    if not partes or (ofx and partes[3] == ","):
        return Revisao("Valor sem representação exata no formato")
    negativo = partes[1] == "-"
    if formato is Formato.CSV_FATURA:
        # Um crédito na fatura pode ser pagamento ou estorno, não receita presumida.
        inferida = None if negativo else Natureza.DESPESA
    else:
        inferida = Natureza.DESPESA if negativo else Natureza.RECEITA

    tipo = tipo.strip()
    if ofx:
        natureza = {"DEBIT": Natureza.DESPESA, "CREDIT": Natureza.RECEITA,
                    "FEE": Natureza.TARIFA, "XFER": Natureza.TRANSFERENCIA}.get(tipo.upper())
    elif tipo:
        try:
            natureza = Natureza(tipo.lower())
        except ValueError:
            return Revisao("Natureza não reconhecida")
    else:
        natureza = inferida

    if natureza is None:
        return Revisao("Natureza ambígua")
    if natureza == Natureza.PAGAMENTO:
        if not negativo:
            return Revisao("Pagamento com sinal divergente")
    elif natureza != Natureza.TRANSFERENCIA:
        esperada = Natureza.DESPESA if natureza == Natureza.TARIFA else natureza
        if esperada != inferida:
            return Revisao("Sinal incompatível com a natureza")
    magnitude = int(partes[2]) * 100 + int((partes[4] or "").ljust(2, "0"))
    if not magnitude:
        return Revisao("Valor sem direção")
    return Dados(natureza, magnitude, data, mes)
