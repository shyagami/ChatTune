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
    elif natureza == Natureza.EMPRESTIMO:
        if formato == Formato.CSV_FATURA or negativo:
            return Revisao("Empréstimo exige uma entrada bancária")
    elif natureza != Natureza.TRANSFERENCIA:
        esperada = Natureza.DESPESA if natureza == Natureza.TARIFA else natureza
        if esperada != inferida:
            return Revisao("Sinal incompatível com a natureza")
    magnitude = int(partes[2]) * 100 + int((partes[4] or "").ljust(2, "0"))
    if not magnitude:
        return Revisao("Valor sem direção")
    return Dados(natureza, magnitude, data, mes)


def _itens_documento(tipo: str, original: bytes, *, comerciais=(), categorias=None,
                       transporte=None):
    """Catálogo comercial local verificado, independente das categorias conhecidas."""
    from documentos import extrair, processar
    if tipo not in ("PDF", "foto") or not isinstance(original, bytes) or not original:
        raise ValueError("Documento inválido")
    linhas = extrair(tipo, original)
    if not linhas:
        yield Revisao("Documento ilegível ou formato não suportado")
    for texto, confiavel in linhas:
        yield processar(texto, confiavel, comerciais, categorias or {}, transporte)


def preparar_documento(tipo, original, **opcoes):
    return list(_itens_documento(tipo, original, **opcoes))


def revisar_documento_sse(destino, medicao, tipo, original, **opcoes):
    """Emitir progresso antes da extração, com revisão local por linha."""
    from catalogo import Componente, transmitir

    from contrato import diretiva
    from secrets import token_hex

    def resumos():
        for item in _itens_documento(tipo, original, **opcoes):
            if isinstance(item, Revisao):
                resumo = f"Revisão necessária — {item.motivo}"
            else:
                resumo = f"Categoria sugerida — {item.categoria}"
            yield dict(linhaId=token_hex(12), estado="pendente", resumo=resumo)

    painel = diretiva(Componente.LOTE, loteId=token_hex(16), quantidadeConfirmadas=0, linhas=[])
    transmitir(destino, medicao, painel, resumos())
