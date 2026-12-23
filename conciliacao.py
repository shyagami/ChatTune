"""Escolhas permitidas por linha. O cliente nunca define valores ou chaves do livro."""
from dataclasses import dataclass
from datetime import date

from competencia import Dados, Natureza
from importacao import Formato

ENTRADAS = (Natureza.RECEITA, Natureza.TRANSFERENCIA, Natureza.EMPRESTIMO)

ROTULOS = {
    Natureza.PAGAMENTO: "Pagamento de fatura · sem nova despesa",
    Natureza.TRANSFERENCIA: "Transferência entre contas próprias",
    Natureza.DESPESA: "Despesa",
    Natureza.TARIFA: "Tarifa",
    Natureza.RECEITA: "Receita",
    Natureza.EMPRESTIMO: "Empréstimo",
}


@dataclass
class Pendencia:
    chave: str
    origem: tuple
    nome: str
    opcoes: dict
    candidatos: tuple
    cartao: bool

    def rotulos(self):
        return [o[0] for o in self.opcoes.values()]


def opcoes(livro, linha, formato, origem, previsto):
    cartao = formato == Formato.CSV_FATURA
    valor = origem[-1]
    saida = valor > 0 if cartao else valor < 0
    tipos = []
    if not cartao and valor > 0:
        tipos = list(ENTRADAS)
    elif previsto:
        tipos = [previsto.natureza]
    elif valor:
        if saida:
            tipos = [Natureza.DESPESA, Natureza.TARIFA]
        if not cartao:
            tipos.append(Natureza.TRANSFERENCIA)
        if valor < 0:
            tipos.insert(0, Natureza.PAGAMENTO)
    candidatos = livro.correspondencias(origem, Natureza.PAGAMENTO in tipos, cartao)
    escolhas = {}
    comuns, disponiveis = candidatos
    # Pagamentos do mesmo lado só participam da verificação de concorrência.
    outros = tuple(r for r in comuns if r[1] != Natureza.PAGAMENTO)
    for destino, natureza, n, dia, descricao in outros + disponiveis:
        if n != abs(valor) or natureza not in tipos:
            continue
        rotulo = (f"Vincular a {descricao or ROTULOS[Natureza(natureza)]} · "
                  f"{date.fromisoformat(dia):%d/%m/%Y} · R$ {n//100},{n%100:02}")
        escolhas.setdefault(destino, (rotulo, None, destino))
    for natureza in tipos:
        dados = Dados(natureza, abs(valor), linha.data, linha.mes)
        prefixo = "Registrar separadamente · " if comuns or disponiveis else ""
        escolhas[natureza.value] = (prefixo + ROTULOS[natureza], dados, None)
    return Pendencia(linha.chave, origem, linha.campos["descricao"], escolhas, candidatos, cartao)
