"""Distribuição inicial e prévia de recálculo sem gravação."""
from datetime import date

from competencia import Dados, Natureza


def distribuir(total: int, quantidade: int, vinculadas: dict[int, int] | None = None):
    """Posições a partir de 1. Os valores vinculados permanecem no total."""
    if type(total) is not int or total < 0 or type(quantidade) is not int or quantidade < 1:
        raise ValueError("Informe o total em centavos e a quantidade de parcelas")
    fixas = vinculadas if vinculadas is not None else {}
    for posicao, valor in fixas.items():
        if type(posicao) is not int or not 1 <= posicao <= quantidade:
            raise ValueError("A proposta removeria uma parcela vinculada")
        if type(valor) is not int or valor < 0:
            raise ValueError("Valor vinculado inválido")
    saldo = total - sum(fixas.values())
    livres = quantidade - len(fixas)
    if saldo < 0 or (not livres and saldo):
        raise ValueError("Total incompatível com as parcelas vinculadas")
    base, residuo = divmod(saldo, livres) if livres else (0, 0)
    valores = []
    for posicao in range(1, quantidade + 1):
        if posicao in fixas:
            valores.append(fixas[posicao])
        else:
            valores.append(base + residuo)
            residuo = 0
    return tuple(valores)


def parcelar(compra: Dados, quantidade: int) -> tuple[Dados, ...]:
    if compra.natureza != Natureza.DESPESA:
        raise ValueError("Informe uma compra")
    inicio = date.fromisoformat(compra.billing_month + "-01")
    parcelas = []
    for i, valor in enumerate(distribuir(compra.centavos, quantidade)):
        anos, mes = divmod(inicio.month - 1 + i, 12)
        competencia = date(inicio.year + anos, mes + 1, 1).isoformat()[:7]
        parcelas.append(Dados(compra.natureza, valor, compra.transaction_date, competencia))
    return tuple(parcelas)
