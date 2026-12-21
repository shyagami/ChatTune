"""Homologação sequencial em loopback. Falhas injetadas apenas no teste."""
import csv
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import subprocess
from http.client import HTTPConnection
import io
import json
import logging
from pathlib import Path
from queue import Queue
from secrets import token_hex
import socket
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sse import HTTP, Servidor, fatura
from contrato import evento
from competencia import Livro

ENTRADA = dict(descricao="Padaria Sol", valorCentavos=4590, data="2026-06-24", contaOuCartaoId="pix-local")
CSV = "cartao,id,data,competencia,descricao,valor\n" + "".join(
    f"teste,id{i},2026-06-24,2026-06,{'Estorno' if i==39 else 'Compra'},1.00\n" for i in range(40))


class Falhas(HTTP):
    def escrever(self, bloco):
        if self.conectado:
            modo = self.server.modo
            if (modo == "queda" and bloco.startswith(b"event: componente") or
                    modo == "parcial" and bloco.startswith(b"event: linha")):
                self.connection.shutdown(socket.SHUT_WR)
                self.conectado = False
                return
            if modo == "invalido" and bloco.startswith(b"event: componente"):
                bloco = b'event: componente\ndata: {"nome":"Outro","props":{}}\n\n'
        super().escrever(bloco)

    def avulsa(self, dados):
        if self.server.modo == "lento":
            time.sleep(.22)
        return super().avulsa(dados)


class Real(unittest.TestCase):
    def setUp(self):
        pasta = self.enterContext(TemporaryDirectory(dir=ROOT))
        self.banco = Path(pasta)/"teste.db"
        with Livro(self.banco):
            pass
        self.s = Servidor(self.banco, handler=Falhas)
        self.s.modo = ""
        self.fila = Queue()
        self.s.medir = lambda rota, tempos: self.fila.put(tempos)
        self.addCleanup(self.s.server_close)
        Thread(target=self.s.serve_forever, args=(.01,), daemon=True).start()
        self.addCleanup(self.s.shutdown)

    def http(self, metodo, path, body=None):
        c = HTTPConnection(*self.s.server_address, timeout=10)
        try:
            c.request(metodo, path, body, {"X-ChatTune":"1"})
            r = c.getresponse()
            return r.status, r.getheader("Content-Type"), r.read().decode()
        finally:
            c.close()

    def post(self, rota, dados, modo="", ident=None):
        self.s.modo = modo
        self.id = ident or token_hex(16)
        body = dados.encode() if isinstance(dados,str) else json.dumps(dados)
        status, tipo, self.raw = self.http("POST", "/"+rota+"/"+self.id, body)
        self.assertEqual(status,200)
        self.assertIn("text/event-stream",tipo)
        ev = []
        for bloco in self.raw.split("\n\n"):
            if bloco and not bloco.startswith(":"):
                nome, linha = bloco.splitlines()
                t, v = nome[7:],json.loads(linha[6:])
                if modo != "invalido":
                    evento(t,v)
                ev.append((t,v))
        if modo not in ("parcial","queda") and ev[-1][0]!="erro":
            self.assertEqual(ev[-1],("fim",{}))
            self.medida = self.fila.get(timeout=3)
        return ev

    def estado(self):
        status, _, raw = self.http("GET","/estado/"+self.id)
        self.assertEqual(status,200)
        return json.loads(raw)

    def quantidade(self):
        with Livro(self.banco) as livro:
            return livro.db.execute("SELECT count(*) FROM lancamentos").fetchone()[0]

    def test_cliente_com_capturas(self):
        capturas = []
        for rota, corpo, modo, nome in [
            ("entrada", {}, "", "TransactionConfirmCard"),
            ("entrada", dict(ENTRADA,valorCentavos=0), "", "GuardrailGateModal"),
            ("relatorio", {"competencia":"2026-06"}, "", "MonthlyReportCard"),
            ("lote", CSV, "", "BatchReviewDrawer"),
            ("entrada", ENTRADA, "", "SilentToast"),
            ("lote", CSV, "invalido", "BatchReviewDrawer"),
            ("entrada", ENTRADA, "queda", "SilentToast"),
        ]:
            self.post(rota, corpo, modo)
            if modo == "queda":
                self.fila.get(timeout=3)
            capturas.append(dict(rota=rota, id=self.id, raw=self.raw, nome=nome,
                                 estado=self.estado() if modo else None))
        subprocess.run([sys.executable, "-B", str(ROOT/"tests/check_upload.py"), "--capturas"],
                       input=json.dumps(capturas), text=True, check=True, timeout=20)
        self.assertEqual(self.quantidade(), 2)

    @unittest.skipUnless("--concorrencia" in sys.argv, "diagnóstico separado")
    def test_concorrencia(self):
        def rodada(ids):
            inicio = Barrier(len(ids), timeout=5)
            def enviar(ident):
                inicio.wait()
                status, _, raw = self.http("POST", "/entrada/"+ident, json.dumps(ENTRADA))
                self.assertEqual(status, 200)
                return raw
            with ThreadPoolExecutor(max_workers=len(ids)) as pool:
                return list(pool.map(enviar, ids))

        distintos = rodada([token_hex(16) for _ in range(4)])
        self.assertTrue(all("event: fim" in raw for raw in distintos))
        self.assertEqual(self.quantidade(), 4)
        self.id = token_hex(16)
        with self.assertLogs("chattune.sse"):
            repetidos = rodada([self.id]*4)
        self.assertEqual(sum("event: fim" in raw for raw in repetidos), 1)
        self.assertEqual(sum("event: erro" in raw for raw in repetidos), 3)
        self.assertEqual(self.estado()["estado"], "concluido")
        self.assertEqual(self.quantidade(), 5)

    def test_fluxos(self):
        for rota, dados, nome in [
            ("entrada",{}, "TransactionConfirmCard"),
            ("entrada",dict(ENTRADA,valorCentavos=0),"GuardrailGateModal"),
            ("relatorio",dict(competencia="2026-06"),"MonthlyReportCard"),
            ("lote",CSV,"BatchReviewDrawer"),("entrada",ENTRADA,"SilentToast")]:
            c=self.post(rota,dados)[-2][1]
            self.assertEqual(c["nome"],nome)
            self.assertNotIn("draft_id",c["props"])
            self.assertEqual(self.quantidade(),int(nome=="SilentToast"))
        self.post("entrada",ENTRADA,"lento")
        self.assertGreater(self.medida["completa"],200)

    def test_quedas(self):
        self.assertEqual(self.post("entrada",ENTRADA,"queda"),[])
        self.assertEqual(self.estado()["componente"]["nome"],"SilentToast")
        self.assertEqual(self.quantidade(),1)
        self.fila.get(timeout=3)
        self.assertEqual(self.http("GET","/estado/"+token_hex(16))[0],404)
        self.assertEqual(self.post("lote",CSV,"parcial")[0][0],"processing_status")
        self.fila.get(timeout=3)
        self.assertEqual(self.estado()["estado"],"revisao")
        ev=self.post("lote",CSV,"invalido")
        self.assertEqual(ev[-2][1]["nome"],"Outro")
        self.assertEqual(len([v for t,v in ev if t=="linha"]),40)
        lote=self.s.lotes[self.id][0]
        linhas=self.estado()["componente"]["props"]["linhas"]
        self.assertEqual(len(linhas),40)
        self.assertEqual(self.quantidade(),1)
        self.assertEqual(self.post("confirmar",[linhas[-1]["linhaId"]],"queda",self.id),[])
        self.fila.get(timeout=3)
        self.assertTrue(lote.original.closed)
        self.assertEqual(self.estado()["estado"],"concluido")
        self.assertEqual(self.quantidade(),40)
        eventos=self.post("lote",CSV)
        self.assertEqual(sum(t=="linha" for t,v in eventos),1)
        props=eventos[-2][1]["props"]
        self.assertEqual(props["quantidadeConfirmadas"],39)
        self.assertEqual(len(props["linhas"]),1)
        self.assertEqual(props["linhas"][0]["estado"],"pendente")
        self.assertEqual(self.quantidade(),40)

    def test_falha(self):
        with self.assertLogs("chattune.sse") as logs:
            erro=self.post("entrada",dict(ENTRADA,valorCentavos=-4590))[-1]
        self.assertEqual(erro[0],"erro")
        self.assertEqual(erro[1]["codigo"],"CTUNE_OPERATION_FAILED")
        self.assertIn(erro[1]["referenciaRastreio"],logs.output[0])
        self.assertNotIn("Padaria",self.raw+logs.output[0])
        self.assertEqual(self.quantidade(),0)

    def test_inatividade_mvp(self):
        def pausado(raw):
            for i, linha in enumerate(fatura(raw)):
                if i == 1:
                    time.sleep(1.15)
                yield linha

        with patch("sse.fatura", pausado), self.assertLogs("chattune.sse") as logs:
            eventos = self.post("lote", CSV)
        self.assertEqual(eventos[-1][0], "erro")
        self.assertEqual(eventos[-1][1]["codigo"], "CTUNE_LATENCY_TIMEOUT")
        self.assertIn(": manutencao", self.raw)
        self.assertEqual(self.estado()["estado"], "erro")
        registro = json.loads(logs.records[0].getMessage())
        self.assertEqual(registro["limiteMs"], 1000)
        self.assertEqual(registro["origem"], "sse.INATIVIDADE_LOTE_MS")
        self.assertGreaterEqual(registro["decorridoMs"], 1000)
        self.assertEqual(self.quantidade(), 0)

        def continuo(raw):
            for i, linha in enumerate(fatura(raw)):
                if i < 3:
                    time.sleep(.4)
                yield linha

        with patch("sse.fatura", continuo):
            self.assertEqual(self.post("lote", CSV)[-1], ("fim", {}))
        self.assertGreater(self.medida["completa"], 1000)

    def test_prazo(self):
        self.s.limite_ms=120
        self.s.origem="teste.inatividade_ms"
        def pausa(raw):
            for i,r in enumerate(fatura(raw)):
                if i==1:
                    time.sleep(.2)
                yield r
        with patch("sse.fatura",pausa), self.assertLogs("chattune.sse") as logs:
            e=self.post("lote",CSV)[-1][1]
        self.assertIn(": manutencao", self.raw)
        self.assertEqual(e["codigo"],"CTUNE_LATENCY_TIMEOUT")
        reg=json.loads(logs.records[0].getMessage())
        self.assertEqual(reg["referenciaRastreio"],e["referenciaRastreio"])
        self.assertEqual((reg["limiteMs"],reg["origem"],reg["etapa"]),(120,"teste.inatividade_ms","lote"))
        self.assertGreaterEqual(reg["decorridoMs"],120)
        self.assertEqual(self.quantidade(),0)
        def lento(raw):
            for i,r in enumerate(fatura(raw)):
                if i<10:
                    time.sleep(.05)
                yield r
        with patch("sse.fatura",lento):
            self.post("lote",CSV)
        self.assertGreater(self.medida["completa"],400)

    def test_medicoes(self):
        if "--medir" not in sys.argv:
            self.skipTest("use --medir")
        saida={}
        for rota,dados,metrica in [("lote",CSV,"primeiro"),("entrada",ENTRADA,"completa")]:
            series=saida[rota]={"aquecimento":[],"medidas":[]}
            for i in range(105):
                self.post(rota,dados)
                m=self.medida
                if rota=="lote":
                    self.assertEqual(len(m["avancos"]),40)
                    self.assertEqual(self.raw.count("event: linha"),40)
                    pontos=[0,*m.pop("avancos"),m["completa"]]
                    m["intervalos"]=[round(b-a,6) for a,b in zip(pontos,pontos[1:])]
                    lote,_=self.s.lotes.pop(self.id)
                    lote._descartar()
                series["aquecimento" if i<5 else "medidas"].append(m)
                del self.s.estados[self.id]
            valores=sorted(m[metrica] for m in series["medidas"])
            series["p95"],series["pior"]=valores[94],valores[-1]
            print(rota,series["p95"],series["pior"],"aquecimento",
                  [x[metrica] for x in series["aquecimento"]])
            if rota=="lote":
                intervalos=sorted(t for m in series["medidas"] for t in m["intervalos"])
                print("intervalos",len(intervalos),intervalos[3894],intervalos[-1])
        self.assertEqual(self.quantidade(),105)
        Path(__file__).with_name("medicoes-sse.json").write_text(json.dumps(saida,indent=2)+"\n")
        self.assertLessEqual(saida["lote"]["p95"],400)
        self.assertLess(saida["entrada"]["p95"],200)


if __name__=="__main__":
    unittest.main(argv=[sys.argv[0]],verbosity=2)
