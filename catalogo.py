"""Modelo local das decisões de apresentação. Transporte definido em contrato.py."""
from dataclasses import dataclass, field
from enum import Enum
from html import escape
from time import monotonic_ns
from typing import Callable


class Componente(Enum):
    AUTOMATICO = "SilentToast"
    CONFIRMACAO = "TransactionConfirmCard"
    LOTE = "BatchReviewDrawer"
    VALIDACAO = "GuardrailGateModal"
    RELATORIO = "MonthlyReportCard"


def selecionar(finalidade: Componente) -> str:
    return finalidade.value


def montar(nome: str, textos: list[str]) -> str:
    """Prévia local sem ações financeiras. Textos são dados de exibição já validados."""
    componente = Componente(nome)
    if type(textos) is not list or not textos or any(type(t) is not str for t in textos):
        raise ValueError("Prévia inválida")
    titulo = {
        Componente.AUTOMATICO: "Lançamento registrado",
        Componente.CONFIRMACAO: "Revise o lançamento",
        Componente.LOTE: "Revise o lote",
        Componente.VALIDACAO: "Validação necessária",
        Componente.RELATORIO: "Relatório mensal",
    }[componente]
    corpo = "".join(f"<p>{escape(t)}</p>" for t in textos)
    if componente is Componente.CONFIRMACAO:
        corpo += '<label>Data <input type="date" required></label><label>Valor em BRL <input inputmode="decimal" required></label>'
    return f'<section data-component="{nome}"><h2>{titulo}</h2>{corpo}</section>'


@dataclass
class Medicao:
    """Instanciar ao receber a requisição no servidor. Relógio em nanossegundos."""
    relogio: Callable[[], int] = monotonic_ns
    progresso_ms: list[float] = field(default_factory=list, init=False)
    completa_ms: float | None = field(default=None, init=False)

    def __post_init__(self):
        self.inicio = self.relogio()

    @property
    def primeiro_ms(self):
        return self.progresso_ms[0] if self.progresso_ms else None

    def _decorrido(self):
        if self.completa_ms is not None:
            raise ValueError("Medição encerrada")
        return (self.relogio() - self.inicio) / 1_000_000

    def progresso(self):
        self.progresso_ms.append(self._decorrido())

    def concluir(self):
        self.completa_ms = self._decorrido()


def transmitir(destino, medicao, componente, linhas=None):
    """Transmissão tipada de resultados já selecionados pelo backend."""
    from contrato import evento, valido
    if not valido("componente", componente):
        raise ValueError("Componente inválido")

    def emitir(tipo, dados):
        destino.write(evento(tipo, dados))
        destino.flush()

    if linhas is not None:
        if componente["nome"] != Componente.LOTE.value:
            raise ValueError("Linhas exigem um lote")
        props = componente["props"]
        emitir("processing_status", {"etapa": "extracao", "mensagem": "Processando lote…"})
        medicao.progresso()
        recebidas = {}
        for linha in linhas:
            emitir("linha", {"loteId": props["loteId"], "linha": linha})
            recebidas[linha["linhaId"]] = linha
        componente = dict(componente, props=dict(props, linhas=list(recebidas.values())))
    emitir("componente", componente)
    emitir("fim", {})
    medicao.concluir()
