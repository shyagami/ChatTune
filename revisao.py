"""Revisão local. O lote assume a posse do buffer de upload em memória."""
from dataclasses import dataclass, replace
from hashlib import sha256
from avulsa import normalizar
from encargos import CATEGORIAS
from datetime import date, datetime
from html import escape
from io import BytesIO
from threading import RLock, Timer
from time import monotonic
from xml.etree import ElementTree

from catalogo import Componente, montar
from competencia import Dados, Livro, Natureza, distancia_meses
from importacao import Formato, Revisao, interpretar
from conciliacao import ENTRADAS, ROTULOS, opcoes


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


def categoria_documento(nome, natureza):
    if natureza == Natureza.EMPRESTIMO:
        return "Empréstimos"
    if natureza == Natureza.PAGAMENTO:
        return "Pagamento de fatura"
    if natureza == Natureza.TRANSFERENCIA:
        return "Transferências"
    if natureza == Natureza.TARIFA:
        return "Tarifas"
    palavras = set(normalizar(nome).split())
    for categoria, termos in (
        ("Alimentação", "mercado supermercado padaria restaurante lanchonete"),
        ("Transporte", "uber taxi metro onibus estacionamento"),
        ("Saúde", "farmacia drogaria hospital"),
        ("Moradia", "aluguel condominio"),
    ):
        if palavras.intersection(termos.split()):
            return categoria
    return "Outros"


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
        self.revisoes = {}
        self.por_indice = {}
        self.entradas = {}
        self.saidas = set()
        self.encargos = {}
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
        por_mes = None
        for indice, linha in enumerate(linhas, 1):
            if not linha.chave or linha.chave in vistas:
                raise ValueError("Identificação ausente ou repetida no lote")
            vistas.add(linha.chave)
            if linha.campos.get("colunas") == "sugeridas":
                self.colunas_sugeridas = True
            resultado = interpretar(formato, linha.campos, linha.data, linha.mes)
            ident = str(indice)
            if linha.conta:
                nome = linha.campos["descricao"]
                if linha.campos.get("encargo"):
                    self.encargos[linha.chave] = (linha.campos["encargo"], bool(linha.campos.get("restituicao")))
                if linha.campos.get("alerta"):
                    resultado = Revisao(linha.campos["alerta"])
                digest = sha256(normalizar(nome).encode()).hexdigest()
                origem = (linha.conta, linha.arquivo, linha.data.toordinal(), digest,
                          int(linha.campos["valor"].replace(".", "")))
                anterior = livro.db.execute("SELECT conta,arquivo,dia,descricao,valor FROM origens_documento WHERE chave=?",
                                            (linha.chave,)).fetchone()
                if anterior:
                    registrado = livro.obter(livro.destino(linha.chave)).dados
                    if (tuple(anterior) == origem and registrado.centavos == abs(origem[-1])
                            and (formato != Formato.CSV_FATURA or registrado.natureza == Natureza.PAGAMENTO
                                 or registrado.billing_month == linha.mes)):
                        self.quantidade_confirmadas += 1
                        if avancar:
                            avancar(indice, linha, None, None)
                        continue
                    if tuple(anterior)[2:] != origem[2:] or isinstance(resultado, Revisao):
                        resultado = Revisao("Identificador já utilizado com dados divergentes")
                else:
                    previsto = resultado if isinstance(resultado, Dados) else None
                    if previsto and previsto.natureza == Natureza.PAGAMENTO:
                        resultado = Revisao("Confirme o pagamento ou vincule ao registro existente.")
                    elif (previsto and previsto.natureza == Natureza.DESPESA
                          and formato == Formato.CSV_EXTRATO and linha.chave not in self.encargos
                          and livro.pagamentos_disponiveis(origem, False)):
                        previsto = None
                        resultado = Revisao("Confira se esta saída corresponde a um pagamento de fatura.")
                    if livro.possivel_repeticao(origem):
                        resultado = Revisao("Possível duplicidade com outro documento desta conta")
                    if (previsto and previsto.natureza == Natureza.TARIFA and livro.tarifa_gerada(origem)):
                        resultado = Revisao("Já existe uma tarifa gerada na transferência. Se for a mesma, deixe esta linha de fora. Para usar o extrato, desvincule a entrada e reimporte.")
                    elif isinstance(resultado, Revisao):
                        self.revisoes[ident] = opcoes(livro, linha, formato, origem, previsto)
                        if resultado.motivo == "Natureza não reconhecida":
                            resultado = Revisao("Como devemos classificar esta movimentação?")
            if isinstance(resultado, Dados):
                try:
                    existente = livro.obter(livro.destino(linha.chave))
                except KeyError:
                    self.aceitas[linha.chave] = resultado
                    if linha.conta:
                        if formato == Formato.CSV_EXTRATO and origem[-1] > 0 and resultado.natureza in ENTRADAS:
                            self.entradas[ident] = (resultado.natureza,) + tuple(
                                tipo for tipo in ENTRADAS if tipo != resultado.natureza)
                        if (formato == Formato.CSV_EXTRATO and origem[-1] < 0
                                and resultado.natureza in (Natureza.DESPESA, Natureza.TRANSFERENCIA)
                                and linha.chave not in self.encargos):
                            self.saidas.add(ident)
                            alternativa = Natureza.TRANSFERENCIA if resultado.natureza == Natureza.DESPESA else Natureza.DESPESA
                            self.entradas[ident] = (resultado.natureza, alternativa)
                        self.por_indice[ident] = linha.chave
                        self.origens[linha.chave] = origem
                        categoria = categoria_documento(nome, resultado.natureza)
                        if linha.chave in self.encargos:
                            encargo, restituicao = self.encargos[linha.chave]
                            categoria = ("Restituição · " if restituicao else "") + CATEGORIAS[encargo]
                        self.detalhes[linha.chave] = (categoria, nome)
                    if resultado.natureza == Natureza.DESPESA and linha.chave not in self.encargos and (not linha.conta or formato == Formato.CSV_FATURA):
                        mes = resultado.billing_month
                        if por_mes is None:
                            por_mes = {}
                            for r in livro.candidatas():
                                d = Dados(Natureza.DESPESA, r["centavos"],
                                          date.fromisoformat(r["transaction_date"]), r["billing_month"])
                                por_mes.setdefault(d.billing_month, []).append((r, d))
                        candidatas = por_mes.get(mes, [])
                        if formato == Formato.CSV_FATURA:
                            descricao = " " + normalizar(linha.campos.get("descricao", "")) + " "
                            candidatas = candidatas + [
                                (r, d) for ciclo, itens in por_mes.items()
                                if abs(distancia_meses(mes, ciclo)) == 1
                                for r, d in itens
                                if " " + normalizar(r["compra"]) + " " in descricao]
                        if candidatas:
                            self.opcoes[indice] = (linha.chave, candidatas)
                    reais, centavos = divmod(resultado.centavos, 100)
                    tipo = "Saída" if ident in self.saidas else "Entrada" if ident in self.entradas else resultado.natureza.value
                    resumo = f"{tipo} de R$ {reais},{centavos:02}"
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
                n = abs(origem[-1])
                if isinstance(resultado, Revisao):
                    if formato == Formato.CSV_FATURA:
                        sentido = "Crédito na fatura" if origem[-1] < 0 else "Cobrança na fatura"
                    else:
                        sentido = "Saída" if origem[-1] < 0 else "Entrada"
                    resumo = f"{sentido} de R$ {n//100},{n%100:02} · {resumo}"
                resumo = f"{linha.data:%d/%m/%Y} · {nome} · {resumo}"
            if linha.campos.get("sugestao"):
                sugestao = ROTULOS.get(linha.campos["sugestao"], linha.campos["sugestao"].replace("_", " "))
                if isinstance(resultado, Revisao) and ident in self.revisoes and linha.campos["sugestao"] in self.revisoes[ident].opcoes:
                    resumo += f" · Sugestão — {sugestao}"
            if avancar:
                avancar(indice, linha, resultado, resumo)
            self.resumos.append(f"Linha {indice} — {resumo}")
        if not vistas:
            raise ValueError("Lote vazio")

    def previa_mensal(self, livro, indice, numero):
        """Compara apenas a parcela escolhida, sem confirmar a importação."""
        from relatorio import mensal
        with self._lock:
            self._validar()
            if (self.confirmado or indice not in self.opcoes or type(numero) is not int
                    or not 1 <= numero <= len(self.opcoes[indice][1])):
                raise ValueError("Selecione uma parcela disponível.")
            origem, candidatas = self.opcoes[indice]
            parcela, anterior = candidatas[numero-1]
            atual = livro.obter(parcela["chave"])
            livro.validar_envio(parcela["chave"], self.envio)
            if atual.anterior is not None or atual.dados != anterior:
                raise ValueError("Parcela alterada. Atualize a revisão.")
            cobranca = self.aceitas[origem]
            divergencias = []
            if (anterior.centavos != cobranca.centavos or
                    anterior.billing_month != cobranca.billing_month):
                divergencias.append(dict(
                    lancamentoId=parcela["chave"],
                    descricao=f"{parcela['compra']} · {parcela['posicao']}/{parcela['quantidade']}",
                    valorRegistradoCentavos=anterior.centavos,
                    valorCobradoCentavos=cobranca.centavos,
                    competenciaCobrada=cobranca.billing_month))
            return mensal(livro, anterior.billing_month, divergencias)

    def _descartar(self):
        self.original.close()
        self.aceitas.clear()
        self.origens.clear()
        self.detalhes.clear()
        self.opcoes.clear()
        self.pendentes.clear()
        self.revisoes.clear()
        self.por_indice.clear()
        self.entradas.clear()
        self.saidas.clear()
        self.encargos.clear()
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

    def confirmar(self, excluir: list[str], criado: datetime, *, livro=None, escolhas=None, conferiu_colunas=False, decisoes=None, categorias=None):
        """Recebe os valores do campo excluir do formulário da prévia."""
        with self._lock:
            self._validar()
            if self.confirmado:
                return
            if self.colunas_sugeridas and conferiu_colunas is not True:
                raise ValueError("Confira as colunas sugeridas antes de gravar")
            decisoes = dict(decisoes or {})
            entradas = {i: decisoes.pop(i) for i in self.entradas.keys() & decisoes.keys()}
            if set(excluir) & decisoes.keys() or set(excluir) | decisoes.keys() != self.pendentes:
                raise ValueError("Revise as pendências e marque as linhas a deixar de fora")
            escolhas = dict(escolhas or {})
            linhas = self.aceitas.copy()
            origens = self.origens.copy()
            detalhes = self.detalhes.copy()
            revisadas = {}
            indices = self.por_indice.copy()
            for ident, numero in entradas.items():
                tipos = self.entradas[ident]
                if type(numero) is not int or not 0 <= numero < len(tipos):
                    raise ValueError("Tipo de entrada inválido")
                if numero == 0:
                    continue
                chave = indices[ident]
                linhas[chave] = replace(linhas[chave], natureza=tipos[numero])
                nome = detalhes[chave][1]
                detalhes[chave] = (categoria_documento(nome, tipos[numero]), nome)
            for ident, numero in decisoes.items():
                pendencia = self.revisoes.get(ident)
                if not pendencia or type(numero) is not int or not 0 <= numero < len(pendencia.opcoes):
                    raise ValueError("Escolha indisponível")
                _, dados, destino = list(pendencia.opcoes.values())[numero]
                chave = pendencia.chave
                revisadas[chave] = (pendencia, destino)
                origens[chave] = pendencia.origem
                if dados:
                    linhas[chave] = dados
                    indices[ident] = chave
                    nome = pendencia.nome
                    detalhes[chave] = (categoria_documento(nome, dados.natureza), nome)
            encargos = {}
            for chave, (tipo, restitui) in self.encargos.items():
                if chave not in linhas or linhas[chave].natureza not in (
                        (Natureza.RECEITA,) if restitui else (Natureza.DESPESA, Natureza.TARIFA)):
                    continue
                encargos[chave] = (tipo, restitui)
                detalhes[chave] = (("Restituição · " if restitui else "") + CATEGORIAS[tipo], detalhes[chave][1])
            for ident, categoria in (categorias or {}).items():
                if ident not in indices or not isinstance(categoria, str) or not 1 <= len(categoria.strip()) <= 48:
                    raise ValueError("Categoria inválida")
                chave = indices[ident]
                detalhes[chave] = (categoria.strip(), detalhes[chave][1])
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
                                                envio=self.envio, origens=origens, revisadas=revisadas, encargos=encargos,
                                                detalhes=detalhes or None)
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
