"""Adaptador HTTP local do MVP, uma operação financeira por vez."""
import csv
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

from avulsa import RevisaoAlterada, RevisaoAvulsa, faltantes
from catalogo import Componente as C
from competencia import Livro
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
                if not isinstance(pedido, dict) or pedido.keys() - {"decisao", "correcoes", "candidato", "versao"}:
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
                if pedido == {"decisao": "fechar"}:
                    revisao.fechar()
                    mensagem = "Revisão descartada."
                else:
                    with Livro(self.server.banco) as livro:
                        revisao.confirmar(livro, pedido["decisao"], agora(),
                                          candidato=pedido.get("candidato"),
                                          correcoes=pedido.get("correcoes"))
                    mensagem = ("Despesa gravada." if pedido["decisao"] == "nova"
                                else "Compra já registrada. Nenhuma despesa adicionada.")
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

    def do_POST(self):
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
        with self.server.operacao:
            try:
                tamanho = int(self.headers["Content-Length"])
                if not 0 <= tamanho <= 12 * 1024**2:
                    raise ValueError
                raw = self.rfile.read(tamanho)
                if len(raw) != tamanho:
                    raise ValueError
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
                estado = "revisao" if self.rota == "lote" else "concluido"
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
            if not valido("mes", mes):
                raise ValueError
            with Livro(self.server.banco) as livro:
                r = livro.relatorio(mes)
            return diretiva(C.RELATORIO, competencia=mes, receitasCentavos=r.receitas,
                            despesasCentavos=r.despesas)
        if not valido("Sugestoes", dados):
            raise ValueError
        if dados.get("valorCentavos") == 0:
            return diretiva(C.VALIDACAO, codigo="VALOR_ZERO", mensagem="Confira o valor.")
        with Livro(self.server.banco) as livro:
            revisao = RevisaoAvulsa.consultar(livro, dados, interacao=self.id)
            cartao = revisao.previa()
            if (not faltantes(dados) and dados["descricao"] == "Padaria Sol"
                    and dados["contaOuCartaoId"] == "pix-local"
                    and not cartao["props"]["possiveisDuplicados"]):
                try:
                    revisao.confirmar(livro, "nova", agora())
                except RevisaoAlterada:
                    cartao = revisao.previa()
                else:
                    return diretiva(C.AUTOMATICO, mensagem="Despesa gravada",
                                    referenciaDesfazer=token_hex(16))
            self.server.revisoes[self.id] = revisao
            return cartao

    def confirmar(self, dados):
        lote, indices = self.server.lotes[self.id]
        if not valido("*texto", dados) or set(dados) - indices.keys():
            raise ValueError
        excluir = [indices[k] for k in dados]
        if set(excluir) != lote.pendentes:
            raise ValueError
        total = lote.quantidade_confirmadas + len(lote.aceitas)
        resultado = diretiva(C.LOTE, loteId=self.id, quantidadeConfirmadas=total, linhas=[])
        with Livro(self.server.banco) as livro:
            lote.confirmar(excluir, agora(), livro=livro)
        del self.server.lotes[self.id]
        return resultado

    def ler(self, raw, fila, parar):
        def avancar(i, linha, resultado, resumo):
            if parar.is_set():
                raise InterruptedError
            fila.put((i, linha, resultado, resumo))

        try:
            with Livro(self.server.banco) as livro:
                lote = Lote(livro, BytesIO(raw), Formato.CSV_FATURA, fatura(raw), avancar=avancar)
            if parar.is_set():
                lote._descartar()
            else:
                fila.put(lote)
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
            if item is None:
                raise ValueError
            if isinstance(item, Lote):
                self.server.lotes[self.id] = item, indices
                return painel()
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
                if isinstance(resultado, Revisao):
                    r.update(estado="pendente", motivoRevisao=resultado.motivo)
                else:
                    r.update(estado="resolvida", valorCentavos=resultado.centavos)
                linhas.append(r)
                self.emitir("linha", dict(loteId=self.id, linha=r))
            atualizar()
