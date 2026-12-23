"""Relatório de uma competência, com comparações sem efeito contábil."""
from catalogo import Componente
from contrato import diretiva, valido


def mensal(livro, mes, comparacoes=()):
    if not valido("mes", mes):
        raise ValueError("Informe uma competência válida.")
    total = livro.relatorio(mes)
    provisorias = []
    for linha in livro.candidatas(mes):
        provisorias.append(dict(descricao=f"{linha['compra']} · {linha['posicao']}/{linha['quantidade']}",
                                valorCentavos=linha["centavos"]))
    return diretiva(Componente.RELATORIO, competencia=mes, receitasCentavos=total.receitas,
                    despesasCentavos=total.despesas, provisorias=provisorias,
                    divergencias=list(comparacoes))
