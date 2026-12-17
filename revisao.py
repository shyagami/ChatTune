"""Revisão local. O lote assume a posse do buffer de upload em memória."""
from dataclasses import dataclass
from datetime import date, datetime
from io import BytesIO
from xml.etree import ElementTree

from catalogo import Componente, montar
from competencia import Dados, Livro
from importacao import Formato, Revisao, interpretar


@dataclass(frozen=True)
class Linha:
    chave: str
    campos: dict[str, str]
    data: date
    mes: str


def linhas_ofx(original: BytesIO, conta: str, mes: str):
    """OFX XML de uma conta, com competência já resolvida para as linhas comuns."""
    if not conta.strip():
        raise ValueError("Conta obrigatória")
    original.seek(0)
    raiz = ElementTree.parse(original)
    for item in raiz.iter("STMTTRN"):
        campos = {no.tag: no.text or "" for no in item}
        identidade = campos.get("FITID", "").strip()
        if not identidade:
            raise ValueError("FITID ausente")
        dia = datetime.strptime(campos["DTPOSTED"][:8], "%Y%m%d").date()
        yield Linha(f"ofx:{len(conta)}:{conta}:{identidade}", campos, dia, mes)


class Lote:
    def __init__(self, livro: Livro, original: BytesIO, formato: Formato, linhas):
        self.livro = livro
        self.original = original
        self.aceitas = {}
        self.pendentes = set()
        self.resumos = []
        vistas = set()
        for indice, linha in enumerate(linhas, 1):
            if not linha.chave or linha.chave in vistas:
                raise ValueError("Identificação ausente ou repetida no lote")
            vistas.add(linha.chave)
            resultado = interpretar(formato, linha.campos, linha.data, linha.mes)
            if isinstance(resultado, Dados):
                try:
                    existente = livro.obter(linha.chave)
                except KeyError:
                    self.aceitas[linha.chave] = resultado
                    reais, centavos = divmod(resultado.centavos, 100)
                    resumo = f"{resultado.natureza.value} de R$ {reais},{centavos:02}"
                else:
                    if existente.dados == resultado:
                        resumo = "Já confirmada"
                    else:
                        resultado = Revisao("Dados divergentes do lançamento confirmado")
            if isinstance(resultado, Revisao):
                self.pendentes.add(str(indice))
                resumo = f"Revisão necessária — {resultado.motivo}"
            self.resumos.append(f"Linha {indice} — {resumo}")
        if not self.resumos:
            raise ValueError("Lote vazio")
        self.confirmado = False

    def previa(self):
        if self.confirmado:
            return montar(Componente.LOTE.value, ["Lote confirmado"])
        painel = montar(Componente.LOTE.value, self.resumos)
        controles = "".join(
            f'<label><input type="checkbox" name="excluir" value="{i}" required>'
            f'Deixar linha {i} de fora</label>'
            for i in sorted(self.pendentes, key=int)
        )
        return (f'<form method="post">{painel}{controles}'
                f'<button>Confirmar linhas aceitas ({len(self.aceitas)})</button></form>')

    def confirmar(self, excluir: list[str], criado: datetime):
        """Recebe os valores do campo excluir do formulário da prévia."""
        if self.confirmado:
            return
        if set(excluir) != self.pendentes:
            raise ValueError("Revise as pendências e marque as linhas a deixar de fora")
        self.livro.gravar_aceitos(self.aceitas.items(), criado)
        self.original.close()
        self.confirmado = True

    def responder(self, metodo: str, corpo: bytes = b"") -> str:
        """Adaptador local para o formulário HTML da mesma instância de lote."""
        if metodo == "POST":
            from urllib.parse import parse_qs

            campos = parse_qs(corpo.decode("ascii"), strict_parsing=True)
            self.confirmar(campos.get("excluir", []), datetime.now().astimezone())
        elif metodo != "GET":
            raise ValueError("Método inválido")
        return self.previa()
