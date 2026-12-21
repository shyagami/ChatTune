"""Revisão local. O lote assume a posse do buffer de upload em memória."""
from dataclasses import dataclass
from hashlib import sha256
from avulsa import normalizar
from datetime import date, datetime
from html import escape
from io import BytesIO
from threading import RLock, Timer
from time import monotonic
from xml.etree import ElementTree

from catalogo import Componente, montar
from competencia import Dados, Livro, Natureza
from importacao import Formato, Revisao, interpretar


@dataclass(frozen=True)
class Linha:
    chave: str
    campos: dict[str, str]
    data: date
    mes: str
    conta: str = ""
    arquivo: str = ""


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
    def __init__(self, livro: Livro, original: BytesIO, formato: Formato, linhas, *,
                 relogio=monotonic, agendar=Timer, avancar=None):
        self._lock = RLock()
        self._agora = relogio
        self._limite = relogio() + 24 * 3600
        self.livro = livro
        self.original = original
        self.aceitas = {}
        self.colunas_sugeridas = False
        self.origens = {}
        self.detalhes = {}
        self.opcoes = {}
        self.pendentes = set()
        self.resumos = []
        self.quantidade_confirmadas = 0
        try:
            self.envio = livro.novo_envio()
            self._ler(livro, formato, linhas, avancar)
        except Exception:
            original.close()
            raise
        self.confirmado = False
        self._timer = agendar(max(0, self._limite - relogio()), self.expirar)
        self._timer.daemon = True
        self._timer.start()

    def _ler(self, livro, formato, linhas, avancar):
        vistas = set()
        por_mes = {}
        for indice, linha in enumerate(linhas, 1):
            if not linha.chave or linha.chave in vistas:
                raise ValueError("Identificação ausente ou repetida no lote")
            vistas.add(linha.chave)
            if linha.campos.get("colunas") == "sugeridas":
                self.colunas_sugeridas = True
            resultado = interpretar(formato, linha.campos, linha.data, linha.mes)
            if linha.conta and isinstance(resultado, Dados):
                nome = linha.campos["descricao"]
                digest = sha256(normalizar(nome).encode()).hexdigest()
                origem = (linha.conta, linha.arquivo, linha.data.toordinal(), digest,
                          int(linha.campos["valor"].replace(".", "")))
                anterior = livro.db.execute("SELECT descricao FROM origens_documento WHERE chave=?",
                                            (linha.chave,)).fetchone()
                if anterior and anterior[0] != digest:
                    resultado = Revisao("Identificador repetido com descrição diferente")
                elif not anterior and livro.possivel_repeticao(origem):
                    resultado = Revisao("Possível duplicidade com outro documento desta conta")
            if isinstance(resultado, Dados):
                try:
                    existente = livro.obter(livro.destino(linha.chave))
                except KeyError:
                    self.aceitas[linha.chave] = resultado
                    if linha.conta:
                        self.origens[linha.chave] = origem
                        self.detalhes[linha.chave] = ("", nome)
                    if resultado.natureza == Natureza.DESPESA:
                        mes = resultado.billing_month
                        if mes not in por_mes:
                            por_mes[mes] = [(r, livro.obter(r["chave"]).dados)
                                            for r in livro.candidatas(mes)]
                        if por_mes[mes]:
                            self.opcoes[indice] = (linha.chave, por_mes[mes])
                    reais, centavos = divmod(resultado.centavos, 100)
                    resumo = f"{resultado.natureza.value} de R$ {reais},{centavos:02}"
                else:
                    if existente.dados == resultado:
                        self.quantidade_confirmadas += 1
                        if avancar:
                            avancar(indice, linha, None, None)
                        continue
                    else:
                        resultado = Revisao("Dados divergentes do lançamento confirmado")
            if isinstance(resultado, Revisao):
                self.pendentes.add(str(indice))
                resumo = f"Revisão necessária — {resultado.motivo}"
            if linha.conta:
                resumo = f"{linha.data:%d/%m/%Y} · {linha.campos['descricao']} · {linha.campos['valor']} · {resumo}"
            if linha.campos.get("sugestao"):
                sugestao = linha.campos["sugestao"].replace("_", " ")
                resumo += f" · Sugestão da IA local — {sugestao}"
            if avancar:
                avancar(indice, linha, resultado, resumo)
            self.resumos.append(f"Linha {indice} — {resumo}")
        if not vistas:
            raise ValueError("Lote vazio")

    def _descartar(self):
        self.original.close()
        self.aceitas.clear()
        self.origens.clear()
        self.detalhes.clear()
        self.opcoes.clear()
        self.pendentes.clear()
        self.resumos.clear()
        self._timer.cancel()

    def expirar(self):
        with self._lock:
            if not self.confirmado and self._agora() >= self._limite:
                self._descartar()

    def _validar(self):
        self.expirar()
        if not self.confirmado and self.original.closed:
            raise TimeoutError("Revisão expirada")

    def previa(self):
        with self._lock:
            self._validar()
            return self._painel()

    def _painel(self):
        if self.confirmado:
            return montar(Componente.LOTE.value, ["Lote confirmado"])
        painel = montar(Componente.LOTE.value, [
            f"Já confirmadas: {self.quantidade_confirmadas}", *self.resumos])
        controles = "".join(
            f'<label><input type="checkbox" name="excluir" value="{i}" required>'
            f'Deixar linha {i} de fora</label>'
            for i in sorted(self.pendentes, key=int)
        )
        for indice, (origem, candidatas) in self.opcoes.items():
            dados = self.aceitas[origem]
            controles += (f'<label>Linha {indice} · {dados.billing_month} · '
                          f'Cobrado R$ {dados.centavos // 100},{dados.centavos % 100:02}'
                          f'<select required name="parcela_{self.envio}_{indice}">'
                          '<option value="">Escolha uma opção</option>'
                          '<option value="nova">Registrar nova despesa</option>')
            for numero, (r, previa) in enumerate(candidatas, 1):
                aviso = " · Valor divergente" if previa.centavos != dados.centavos else ""
                controles += (f'<option value="{numero}">{escape(r["compra"])} · '
                              f'{r["posicao"]}/{r["quantidade"]} · {previa.transaction_date:%d/%m/%Y}'
                              f' · Provisório R$ {previa.centavos // 100},{previa.centavos % 100:02}'
                              f'{aviso}</option>')
            controles += '</select></label>'
        return (f'<form method="post">{painel}{controles}'
                f'<button>Confirmar linhas aceitas ({len(self.aceitas)})</button></form>')

    def confirmar(self, excluir: list[str], criado: datetime, *, livro=None, escolhas=None, conferiu_colunas=False):
        """Recebe os valores do campo excluir do formulário da prévia."""
        with self._lock:
            self._validar()
            if self.confirmado:
                return
            if self.colunas_sugeridas and conferiu_colunas is not True:
                raise ValueError("Confira as colunas sugeridas antes de gravar")
            if set(excluir) != self.pendentes:
                raise ValueError("Revise as pendências e marque as linhas a deixar de fora")
            escolhas = dict(escolhas or {})
            linhas = self.aceitas.copy()
            vinculos = []
            for indice, (origem, candidatas) in self.opcoes.items():
                valor = escolhas.pop(f"parcela_{self.envio}_{indice}", [])
                if valor == ["nova"]:
                    continue
                for numero, (r, previa) in enumerate(candidatas, 1):
                    if valor == [str(numero)]:
                        vinculos.append((origem, r["chave"], previa, linhas.pop(origem)))
                        break
                else:
                    raise ValueError("Escolha uma opção válida para cada cobrança")
            if escolhas:
                raise ValueError("Opção desconhecida")
            (livro or self.livro).gravar_aceitos(linhas.items(), criado, vinculos=vinculos,
                                                envio=self.envio, origens=self.origens,
                                                detalhes=self.detalhes or None)
            self._descartar()
            self.confirmado = True

    def responder(self, metodo: str, corpo: bytes = b"") -> str:
        """Adaptador local para o formulário HTML da mesma instância de lote."""
        if metodo == "POST":
            from urllib.parse import parse_qs

            campos = parse_qs(corpo.decode("ascii"), strict_parsing=True, keep_blank_values=True)
            self.confirmar(campos.pop("excluir", []), datetime.now().astimezone(),
                           escolhas=campos)
        elif metodo != "GET":
            raise ValueError("Método inválido")
        return self.previa()


class RevisaoParcela:
    """Uma cobrança já associada a uma parcela candidata pelo chamador local."""

    def __init__(self, livro: Livro, chave: str, cobranca: Dados, envio: int):
        item = livro.obter(chave)
        if (item.anterior is not None or item.dados.natureza != Natureza.DESPESA
                or cobranca.natureza != Natureza.DESPESA):
            raise ValueError("Informe uma parcela provisória e uma cobrança de despesa")
        self.livro = livro
        self.chave = chave
        self.provisoria = item.dados
        self.cobranca = cobranca
        self.envio = envio

    def _validar_previa(self):
        atual = self.livro.obter(self.chave)
        if atual.anterior is not None or atual.dados != self.provisoria:
            raise ValueError("Parcela alterada. Atualize a revisão")
        self.livro.validar_envio(self.chave, self.envio)

    def relatorio_em_revisao(self):
        """Mostra a diferença separada do total da competência provisória."""
        from contrato import diretiva

        self._validar_previa()
        mes = self.provisoria.billing_month
        total = self.livro.relatorio(mes)
        divergencias = []
        if self.provisoria.centavos != self.cobranca.centavos:
            divergencias.append(dict(lancamentoId=self.chave,
                                     valorRegistradoCentavos=self.provisoria.centavos,
                                     valorCobradoCentavos=self.cobranca.centavos))
        return diretiva(Componente.RELATORIO, competencia=mes,
                        receitasCentavos=total.receitas, despesasCentavos=total.despesas,
                        divergencias=divergencias)

    def responder(self, metodo: str, corpo: bytes = b"") -> str:
        def exibir(dados):
            reais, centavos = divmod(dados.centavos, 100)
            return (f"R$ {reais},{centavos:02} · operação em "
                    f"{dados.transaction_date:%d/%m/%Y} · competência {dados.billing_month}")

        if metodo == "POST" and corpo == b"acao=confirmar":
            item = self.livro.confirmar(self.chave, self.cobranca, self.envio)
            return montar(Componente.LOTE.value, ["Parcela vinculada", exibir(item.dados)])
        if metodo != "GET" or corpo:
            raise ValueError("Ação inválida")
        self._validar_previa()
        aviso = ("Valor divergente" if self.cobranca.centavos != self.provisoria.centavos
                 else "Confira a parcela")
        painel = montar(Componente.LOTE.value, [
            aviso, "Provisório · " + exibir(self.provisoria),
            "Cobrado · " + exibir(self.cobranca),
            "O relatório mantém o valor provisório até a confirmação.",
        ])
        return (f'<form method="post">{painel}'
                '<button name="acao" value="confirmar">Confirmar vínculo</button></form>')
