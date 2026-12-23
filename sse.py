"""Adaptador HTTP local do MVP, uma operação financeira por vez."""
import csv
import edicao_parcelas
import transferencias
import pagamentos
from relatorio import mensal
import encargos
from comprovantes import comprovante, TIPOS
from urllib.parse import unquote
from arquivos import importar, ArquivoIncompativel
from layout_local import sugerir_layout
from llm_local import LayoutInseguro
from hashlib import sha256
import json
import logging
import re
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO, StringIO
from pathlib import Path
from queue import Queue, Empty
from secrets import token_hex
from threading import Lock, Thread, Event
from time import monotonic_ns

from avulsa import RevisaoAlterada, RevisaoAvulsa, faltantes, ler_texto_pix
from catalogo import Componente as C
from competencia import Livro
from conciliacao import ROTULOS
from contrato import diretiva, evento, valido
from importacao import Formato, Revisao
from revisao import Linha, Lote

BASE = Path(__file__).parent
INATIVIDADE_LOTE_MS = 1_000
LOG = logging.getLogger("chattune.sse")


def agora():
    return datetime.now().astimezone()


def fatura(raw):
    for r in csv.DictReader(StringIO(raw.decode("utf-8-sig")), strict=True):
        if not r["id"].strip() or not r["cartao"].strip():
            raise ValueError
        chave = f'fatura:{len(r["cartao"])}:{r["cartao"]}:{r["id"]}'
        yield Linha(chave, r, date.fromisoformat(r["data"]), r["competencia"])


class Servidor(ThreadingHTTPServer):
    def __init__(self, banco, *, limite_ms=None, origem=None, handler=None):
        if limite_ms is None and origem is None:
            limite_ms, origem = INATIVIDADE_LOTE_MS, "sse.INATIVIDADE_LOTE_MS"
        if type(limite_ms) is not int or limite_ms <= 0 or not origem:
            raise ValueError("Configuração de inatividade inválida")
        self.banco = banco
        self.limite_ms, self.origem = limite_ms, origem
        self.estados, self.lotes = {}, {}
        self.revisoes = {}
        self.decisoes = {}
        self.assinaturas = {}
        self.inferencia = Lock()
        self.operacao = Lock()
        super().__init__(("127.0.0.1", 0), handler or HTTP)

    def medir(self, rota, tempos):
        pass


class HTTP(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Não registrar URLs nem conteúdo financeiro.

    def handle_one_request(self):
        self.inicio = monotonic_ns()
        super().handle_one_request()

    def resposta(self, tipo, corpo, status=200):
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        if self.path == "/encargos":
            return self.resposta("text/html; charset=utf-8", (BASE/"tests/encargos.html").read_bytes())
        if self.path in ("/transferencias", "/pagamentos"):
            return self.resposta("text/html; charset=utf-8", (BASE/"tests"/(self.path[1:] + ".html")).read_bytes())
        if self.path in ("/parcelamentos", "/parcelamentos?salvo"):
            return self.resposta("text/html; charset=utf-8", (BASE/"tests/parcelamentos.html").read_bytes())
        if self.path in ("/?manual", "/?relatorio"):
            self.path = "/"
        if self.path in ("/", "/cliente.js", "/contrato.json"):
            caminho, tipo = {"/": ("tests/upload.html", "text/html"),
                             "/cliente.js": ("cliente.js", "text/javascript"),
                             "/contrato.json": ("contrato.json", "application/json")}[self.path]
            return self.resposta(tipo + "; charset=utf-8", (BASE / caminho).read_bytes())
        estado = self.server.estados.get(self.path.removeprefix("/estado/"))
        if not self.path.startswith("/estado/") or not estado:
            return self.resposta("application/json", b"{}", 404)
        self.resposta("application/json", json.dumps(estado).encode())

    def escrever(self, bloco):
        if self.conectado:
            try:
                self.wfile.write(bloco)
                self.wfile.flush()
            except OSError:
                self.conectado = False  # Concluir o processamento e publicar o estado.

    def emitir(self, tipo, dados):
        self.escrever(evento(tipo, dados))

    def ms(self):
        return (monotonic_ns() - self.inicio) / 1e6

    def falha(self, timeout=False):
        codigo = "CTUNE_LATENCY_TIMEOUT" if timeout else "CTUNE_OPERATION_FAILED"
        ref = token_hex(12)
        mensagem = "Processamento sem avanço." if timeout else "Não foi possível concluir a operação."
        dados = dict(codigo=codigo, mensagem=mensagem, referenciaRastreio=ref)
        LOG.error("%s", json.dumps(dict(codigo=codigo, referenciaRastreio=ref, etapa=self.rota,
                  decorridoMs=self.ms(), limiteMs=self.server.limite_ms if timeout else None,
                  origem=self.server.origem if timeout else None)))
        if self.publicar:
            self.server.estados[self.id] = dict(estado="erro", erro=dados)
        self.emitir("erro", dados)

    def decidir(self, ident):
        with self.server.operacao:
            try:
                tamanho = int(self.headers["Content-Length"])
                if not 0 < tamanho <= 16384:
                    raise ValueError
                pedido = json.loads(self.rfile.read(tamanho))
                if not isinstance(pedido, dict) or pedido.keys() - {"decisao", "correcoes", "candidato", "versao", "regra"}:
                    raise ValueError
                assinatura = sha256(json.dumps(pedido, sort_keys=True).encode()).digest()
                if ident in self.server.decisoes:
                    if self.server.decisoes[ident] != assinatura:
                        return self.resposta("application/json", b"{}", 409)
                    estado = self.server.estados[ident]
                    return self.resposta("application/json", json.dumps(estado).encode())
                revisao = self.server.revisoes[ident]
                versao = pedido.pop("versao", 0)
                if type(versao) is not int or versao != revisao.versao:
                    return self.resposta("application/json", b"{}", 409)
                if pedido.get("decisao") == "consultar" and set(pedido) == {"decisao", "correcoes"}:
                    campos = pedido["correcoes"]
                    if not valido("Sugestoes", campos) or campos.get("contaOuCartaoId") != "pix-local":
                        raise ValueError
                    with Livro(self.server.banco) as livro:
                        nova = RevisaoAvulsa.consultar(livro, campos, interacao=ident)
                    nova.versao = revisao.versao + 1
                    estado = dict(estado="concluido", componente=nova.previa())
                    revisao.fechar()
                    self.server.revisoes[ident] = nova
                    self.server.estados[ident] = estado
                    return self.resposta("application/json", json.dumps(estado).encode())
                if pedido == {"decisao": "fechar"}:
                    revisao.fechar()
                    mensagem = "Revisão descartada."
                else:
                    with Livro(self.server.banco) as livro:
                        revisao.confirmar(livro, pedido["decisao"], agora(),
                                          candidato=pedido.get("candidato"),
                                          correcoes=pedido.get("correcoes"), regra=pedido.get("regra", "manter"))
                    mensagem = ("Despesa gravada." if pedido["decisao"] == "nova"
                                else "Compra já registrada. Nenhuma despesa adicionada.")
                    if pedido.get("regra") == "atualizar":
                        mensagem += " Categoria salva para as próximas despesas."
                    elif pedido.get("regra") == "automatizar":
                        mensagem += " Gravação automática ativada para entradas Pix explícitas."
                    elif pedido.get("regra") == "desativar":
                        mensagem += " Regra desativada para as próximas despesas."
                self.server.decisoes[ident] = assinatura
                del self.server.revisoes[ident]
                estado = dict(estado="encerrado", mensagem=mensagem)
                self.server.estados[ident] = estado
            except RevisaoAlterada:
                estado = dict(estado="concluido", componente=revisao.previa())
                self.server.estados[ident] = estado
                return self.resposta("application/json", json.dumps(estado).encode(), 409)
            except (ValueError, TypeError, KeyError):
                return self.resposta("application/json", b"{}", 422)
        self.resposta("application/json", json.dumps(estado).encode())

    def desfazer_entrada(self, ident):
        try:
            tamanho = int(self.headers["Content-Length"])
            if not 0 < tamanho <= 256:
                raise ValueError
            dados = json.loads(self.rfile.read(tamanho))
            if not isinstance(dados, dict) or set(dados) != {"referenciaDesfazer"}:
                raise ValueError
            referencia = dados["referenciaDesfazer"]
            if not isinstance(referencia, str) or not re.fullmatch("[a-f0-9]{32}", referencia):
                raise ValueError
            with self.server.operacao, Livro(self.server.banco) as livro:
                livro.desfazer_entrada(ident, referencia)
                estado = dict(estado="encerrado", mensagem="Despesa desfeita e retirada do relatório.")
                self.server.estados[ident] = estado
        except (TypeError, ValueError, KeyError):
            return self.resposta("application/json", b"{}", 409)
        self.resposta("application/json", json.dumps(estado).encode())

    def analisar_layout(self):
        if not self.server.inferencia.acquire(blocking=False):
            return self.resposta("application/json", b'{"erro":"Modelo ocupado. Tente novamente."}', 503)
        try:
            tamanho = int(self.headers["Content-Length"])
            if not 0 < tamanho <= 12 * 1024**2:
                raise ValueError
            raw = self.rfile.read(tamanho)
            if len(raw) != tamanho:
                raise ValueError
            mapa = sugerir_layout(raw)
        except LayoutInseguro as erro:
            return self.resposta("application/json", json.dumps({"erro":str(erro)}).encode(), 422)
        except Exception:
            return self.resposta("application/json", json.dumps({"erro":"Layout não reconhecido. Use o leitor normal."}).encode(), 422)
        finally:
            self.server.inferencia.release()
        self.resposta("application/json", json.dumps(mapa).encode())

    def bancos_parcelas(self):
        return {"principal": self.server.banco}

    def parcelamentos(self):
        try:
            tamanho = int(self.headers["Content-Length"])
            if not 0 < tamanho <= 16384:
                raise ValueError
            dados = json.loads(self.rfile.read(tamanho))
            bancos = self.bancos_parcelas()
            if dados == {}:
                resultado = []
                for nome, banco in bancos.items():
                    with Livro(banco) as livro:
                        resultado.extend(dict(item, banco=nome) for item in edicao_parcelas.listar(livro))
            else:
                banco = bancos[dados.pop("banco")]
                with Livro(banco) as livro:
                    resultado = edicao_parcelas.editar(livro, **dados)
        except (KeyError, TypeError, AttributeError, ValueError, OverflowError) as erro:
            mensagem = str(erro) if type(erro) is ValueError and str(erro) else "Confira os dados da compra."
            return self.resposta("application/json", json.dumps(dict(erro=mensagem)).encode(), 422)
        return self.resposta("application/json", json.dumps(resultado).encode())

    def do_POST(self):
        if self.path == "/previa-relatorio" and self.headers.get("X-ChatTune") == "1":
            try:
                tamanho = int(self.headers.get("Content-Length", "0"))
                if not 0 < tamanho <= 1024:
                    raise ValueError
                pedido = json.loads(self.rfile.read(tamanho))
                with self.server.operacao, Livro(self.server.banco) as livro, livro.db:
                    livro.db.execute("BEGIN")
                    lote, indices = self.server.lotes[pedido["loteId"]]
                    indice = int(indices[pedido["linhaId"]])
                    resultado = lote.previa_mensal(livro, indice, pedido["opcao"])
                return self.resposta("application/json", json.dumps(resultado).encode())
            except (KeyError, TypeError, ValueError, TimeoutError, RecursionError):
                return self.resposta("application/json", b"{}", 422)
        if self.path == "/encargos" and self.headers.get("X-ChatTune") == "1":
            try:
                tamanho = int(self.headers.get("Content-Length", "0"))
                if not 0 < tamanho <= 16384:
                    raise ValueError("Confira o tamanho dos dados.")
                resultado = encargos.recalcular(json.loads(self.rfile.read(tamanho)))
            except (TypeError, ValueError, RecursionError) as erro:
                mensagem = str(erro) if type(erro) is ValueError else "Confira os dados."
                return self.resposta("application/json", json.dumps(dict(erro=mensagem)).encode(), 422)
            return self.resposta("application/json", json.dumps(resultado).encode())
        if self.path in ("/transferencias", "/pagamentos") and self.headers.get("X-ChatTune") == "1":
            try:
                n = int(self.headers["Content-Length"])
                if not 0 < n <= 4096:
                    raise ValueError
                pedido = json.loads(self.rfile.read(n))
                with self.server.operacao, Livro(self.server.banco) as livro:
                    modulo = pagamentos if self.path == "/pagamentos" else transferencias
                    resposta = modulo.operar(livro, pedido)
                return self.resposta("application/json", json.dumps(resposta).encode())
            except (KeyError, TypeError, AttributeError, ValueError) as erro:
                msg = str(erro) if type(erro) is ValueError and str(erro) else "Confira os dados da operação."
                return self.resposta("application/json", json.dumps(dict(erro=msg)).encode(), 422)
        if self.path == "/parcelamentos" and self.headers.get("X-ChatTune") == "1":
            with self.server.operacao:
                return self.parcelamentos()
        if self.path == "/layout" and self.headers.get("X-ChatTune") == "1":
            return self.analisar_layout()
        desfazer = re.fullmatch(r"/desfazer/([a-f0-9]{32})", self.path)
        if desfazer and self.headers.get("X-ChatTune") == "1":
            return self.desfazer_entrada(desfazer[1])
        decisao = re.fullmatch(r"/decidir/([a-f0-9]{32})", self.path)
        if decisao and self.headers.get("X-ChatTune") == "1":
            return self.decidir(decisao[1])
        match = re.fullmatch(r"/(lote|confirmar|entrada|relatorio)/([a-f0-9]{32})", self.path)
        if not match or self.headers.get("X-ChatTune") != "1":
            return self.resposta("text/plain", b"", 400)
        self.rota, self.id = match.groups()
        self.conectado, self.publicar = True, False
        self.tempos = {"avancos": []}
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.pix = None
        try:
            tamanho = int(self.headers["Content-Length"])
            if not 0 <= tamanho <= 12 * 1024**2:
                raise ValueError
            raw = self.rfile.read(tamanho)
            if len(raw) != tamanho:
                raise ValueError
            tipo = self.headers.get("X-Documento")
            if self.rota == "lote" and tipo in TIPOS:
                if not self.server.inferencia.acquire(blocking=False):
                    raise ArquivoIncompativel("Outra leitura em andamento. Tente novamente.")
                try:
                    self.pix = comprovante(raw, tipo, unquote(self.headers.get("X-Origem", "")))
                    raw = b""
                    self.inicio = monotonic_ns()
                finally:
                    self.server.inferencia.release()
        except ArquivoIncompativel as erro:
            self.emitir("componente", diretiva(C.VALIDACAO, codigo="ARQUIVO", mensagem=str(erro)))
            return self.emitir("fim", {})
        except Exception:
            return self.falha()
        with self.server.operacao:
            try:
                chave = (self.rota, self.id)
                assinatura = sha256(raw).digest()
                if chave in self.server.assinaturas:
                    if self.server.assinaturas[chave] != assinatura:
                        raise ValueError("Envio conflitante")
                    resultado = self.server.estados[self.id]["componente"]
                elif self.rota == "confirmar":
                    resultado = self.confirmar(json.loads(raw))
                elif self.id in self.server.estados:
                    raise ValueError
                else:
                    self.publicar = True
                    if self.rota == "lote":
                        resultado = self.processar(raw)
                        if resultado is None:
                            return
                    else:
                        resultado = self.avulsa(json.loads(raw))
                if self.rota in ("entrada", "confirmar"):
                    self.server.assinaturas[chave] = assinatura
                estado = "revisao" if self.rota == "lote" and resultado["nome"] == C.LOTE.value else "concluido"
                self.server.estados[self.id] = dict(estado=estado, componente=resultado)
                self.emitir("componente", resultado)
                self.emitir("fim", {})
                self.tempos["completa"] = self.ms()
                self.server.medir(self.rota, self.tempos)
            except Exception:
                self.falha()

    def avulsa(self, dados):
        if self.rota == "relatorio":
            mes = dados["competencia"]
            with Livro(self.server.banco) as livro, livro.db:
                livro.db.execute("BEGIN")
                return mensal(livro, mes)
        explicita = isinstance(dados, dict) and set(dados) == {"texto"}
        if explicita:
            dados = ler_texto_pix(dados["texto"])
        if not valido("Sugestoes", dados):
            raise ValueError
        if dados.get("valorCentavos") == 0:
            return diretiva(C.VALIDACAO, codigo="VALOR_ZERO", mensagem="Confira o valor.")
        with Livro(self.server.banco) as livro:
            revisao = RevisaoAvulsa.consultar(livro, dados, interacao=self.id)
            cartao = revisao.previa()
            if (explicita and not faltantes(dados) and revisao.permite_automacao
                    and dados["contaOuCartaoId"] == "pix-local"
                    and not cartao["props"]["possiveisDuplicados"]):
                referencia = token_hex(16)
                try:
                    revisao.confirmar(livro, "nova", agora(), referencia=referencia)
                except RevisaoAlterada:
                    cartao = revisao.previa()
                else:
                    return diretiva(C.AUTOMATICO, mensagem="Despesa gravada",
                                    referenciaDesfazer=referencia)
            self.server.revisoes[self.id] = revisao
            return cartao

    def confirmar(self, dados):
        lote, indices = self.server.lotes[self.id]
        conferiu = False
        decisoes, categorias, escolhas = {}, {}, {}
        if isinstance(dados, dict):
            if dados.keys() - {"conferiuColunas", "excluir", "decisoes", "categorias"}:
                raise ValueError
            conferiu = dados.get("conferiuColunas", False)
            categorias = {indices[k]: v for k, v in dados.get("categorias", {}).items()}
            for k, numero in dados.get("decisoes", {}).items():
                ident = indices[k]
                if type(numero) is not int or numero < 0:
                    raise ValueError
                if int(ident) in lote.opcoes:
                    escolhas[f"parcela_{lote.envio}_{ident}"] = ["nova" if numero == 0 else str(numero)]
                else:
                    decisoes[ident] = numero
            dados = dados["excluir"]
        if not valido("*texto", dados) or set(dados) - indices.keys():
            raise ValueError
        excluir = [indices[k] for k in dados]
        total = lote.quantidade_confirmadas + len(lote.aceitas) + len(decisoes.keys() - lote.entradas.keys())
        resultado = diretiva(C.LOTE, loteId=self.id, quantidadeConfirmadas=total, linhas=[])
        with Livro(self.server.banco) as livro:
            lote.confirmar(excluir, agora(), livro=livro, conferiu_colunas=conferiu,
                           decisoes=decisoes, categorias=categorias, escolhas=escolhas)
        del self.server.lotes[self.id]
        return resultado

    def ler(self, raw, fila, parar):
        def avancar(i, linha, resultado, resumo):
            if parar.is_set():
                raise InterruptedError
            fila.put((i, linha, resultado, resumo))

        try:
            with Livro(self.server.banco) as livro:
                tipo = self.headers.get("X-Documento")
                layout = self.headers.get("X-Layout")
                if self.pix:
                    formato, registros = self.pix
                elif tipo and (layout or not raw.startswith(b"cartao,id,data,competencia,descricao,valor")):
                    formato, registros = importar(raw, tipo, unquote(self.headers.get("X-Origem", "")),
                                                  self.headers.get("X-Competencia", ""),
                                                  mapa=json.loads(layout) if layout else None)
                else:
                    formato, registros = Formato.CSV_FATURA, fatura(raw)
                lote = Lote(livro, BytesIO(raw), formato, registros, avancar=avancar)
            if parar.is_set():
                lote._descartar()
            else:
                fila.put(lote)
        except ArquivoIncompativel as erro:
            fila.put(str(erro))
        except Exception:
            fila.put(None)

    def processar(self, raw):
        fila, parar = Queue(), Event()
        linhas, indices, total = [], {}, 0
        def painel():
            return diretiva(C.LOTE, loteId=self.id, quantidadeConfirmadas=total, linhas=linhas.copy())

        def atualizar():
            self.server.estados[self.id] = dict(estado="processando", componente=painel())

        atualizar()
        Thread(target=self.ler, args=(raw, fila, parar), daemon=True).start()
        limite = self.server.limite_ms
        ultimo = 0
        while True:
            restante = limite - (self.ms() - ultimo)
            if restante <= 0:
                parar.set()
                self.falha(True)
                return
            try:
                item = fila.get(timeout=min(.25, restante / 2000))
            except Empty:
                self.escrever(b": manutencao\n\n")
                continue
            if isinstance(item, str):
                return diretiva(C.VALIDACAO, codigo="ARQUIVO", mensagem=item)
            if item is None:
                raise ValueError
            if isinstance(item, Lote):
                for r in linhas:
                    ident = indices[r["linhaId"]]
                    if ident in item.revisoes:
                        pendencia = item.revisoes[ident]
                        r["opcoes"] = pendencia.rotulos()
                    if ident in item.saidas:
                        r["saida"] = True
                    if ident in item.entradas:
                        r["opcoes"] = [ROTULOS[t] for t in item.entradas[ident]]
                    if ident in item.por_indice:
                        r["categoria"] = item.detalhes[item.por_indice[ident]][0]
                    if int(ident) in item.opcoes:
                        _, candidatas = item.opcoes[int(ident)]
                        r.update(estado="pendente", parcela=True, motivoRevisao="Confira a parcela",
                                 opcoes=["Registrar como compra separada"] + [
                                     f"Vincular à parcela {p['posicao']}/{p['quantidade']} · "
                                     f"{p['compra']} · {d.billing_month} · R$ {d.centavos//100},{d.centavos%100:02}"
                                     for p, d in candidatas])
                self.server.lotes[self.id] = item, indices
                return diretiva(C.LOTE, loteId=self.id, quantidadeConfirmadas=total,
                                linhas=linhas, conferirColunas=item.colunas_sugeridas)
            ultimo = self.ms()
            self.tempos["avancos"].append(ultimo)
            i, linha, resultado, resumo = item
            if i == 1:
                self.emitir("processing_status", dict(etapa="leitura", mensagem="Primeira linha processada"))
                self.tempos["primeiro"] = self.ms()
            if resultado is None:
                total += 1
            else:
                chave = token_hex(12)
                indices[chave] = str(i)
                r = dict(linhaId=chave, resumo=resumo, data=linha.data.isoformat())
                if linha.campos.get("sugestao") and not isinstance(resultado, Revisao):
                    r["sugestao"] = linha.campos["sugestao"].replace("_", " ")
                if isinstance(resultado, Revisao):
                    r.update(estado="pendente", motivoRevisao=resultado.motivo)
                else:
                    r.update(estado="resolvida", valorCentavos=resultado.centavos)
                linhas.append(r)
                self.emitir("linha", dict(loteId=self.id, linha=r))
            atualizar()
