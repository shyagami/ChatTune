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

EXPLICITA = {"texto": "Padaria Sol | 45,90 | 24/06/2026 | Pix"}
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
        with Livro(self.banco) as livro, livro.db:
            livro.db.execute("""INSERT INTO regras_categoria VALUES
                              ('pix-local','padaria sol','Alimentação',1)""")
        self.s = Servidor(self.banco, handler=Falhas)
        self.s.modo = ""
        self.fila = Queue()
        self.s.medir = lambda rota, tempos: self.fila.put(tempos)
        self.addCleanup(self.s.server_close)
        Thread(target=self.s.serve_forever, args=(.01,), daemon=True).start()
        self.addCleanup(self.s.shutdown)

    def http(self, metodo, path, body=None, headers=None):
        c = HTTPConnection(*self.s.server_address, timeout=10)
        try:
            c.request(metodo, path, body, {"X-ChatTune":"1", **(headers or {})})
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
            ("entrada", EXPLICITA, "", "SilentToast"),
            ("lote", CSV, "invalido", "BatchReviewDrawer"),
            ("entrada", EXPLICITA, "queda", "TransactionConfirmCard"),
        ]:
            self.post(rota, corpo, modo)
            if modo == "queda":
                self.fila.get(timeout=3)
            capturas.append(dict(rota=rota, id=self.id, raw=self.raw, nome=nome,
                                 estado=self.estado() if modo else None))
        subprocess.run([sys.executable, "-B", str(ROOT/"tests/check_upload.py"), "--capturas"],
                       input=json.dumps(capturas), text=True, check=True, timeout=20)
        self.assertEqual(self.quantidade(), 1)

    @unittest.skipUnless("--concorrencia" in sys.argv, "diagnóstico separado")
    def test_concorrencia(self):
        def rodada(ids):
            inicio = Barrier(len(ids), timeout=5)
            def enviar(ident):
                inicio.wait()
                status, _, raw = self.http("POST", "/entrada/"+ident, json.dumps(EXPLICITA))
                self.assertEqual(status, 200)
                return raw
            with ThreadPoolExecutor(max_workers=len(ids)) as pool:
                return list(pool.map(enviar, ids))

        distintos = rodada([token_hex(16) for _ in range(4)])
        self.assertTrue(all("event: fim" in raw for raw in distintos))
        self.assertEqual(sum("SilentToast" in raw for raw in distintos), 1)
        self.assertEqual(sum("TransactionConfirmCard" in raw for raw in distintos), 3)
        self.assertEqual(self.quantidade(), 1)
        self.id = token_hex(16)
        repetidos = rodada([self.id]*4)
        self.assertEqual(sum("event: fim" in raw for raw in repetidos), 4)
        self.assertEqual(sum("event: erro" in raw for raw in repetidos), 0)
        self.assertEqual(self.estado()["estado"], "concluido")
        self.assertEqual(self.quantidade(), 1)

    def test_decisao_avulsa(self):
        def decidir(**pedido):
            return self.http("POST", "/decidir/"+self.id, json.dumps(pedido))[0]

        self.post("entrada", {})
        self.assertEqual(decidir(decisao="fechar"), 200)
        self.assertEqual(self.estado()["estado"], "encerrado")
        self.assertNotIn(self.id, self.s.revisoes)
        self.assertEqual(decidir(decisao="nova", correcoes=ENTRADA), 409)
        self.assertEqual(self.quantidade(), 0)

        self.post("entrada", {"contaOuCartaoId":"pix-local"})
        self.assertEqual(decidir(decisao="nova"), 422)
        self.assertEqual(decidir(decisao="nova", correcoes=ENTRADA), 409)
        self.assertEqual(self.estado()["componente"]["props"]["categoriaRegra"], "Alimentação")
        self.assertEqual(decidir(decisao="nova", correcoes=ENTRADA, versao=1), 200)
        chave = "entrada:" + self.id
        self.assertEqual(decidir(decisao="nova", correcoes=ENTRADA, versao=1), 200)
        self.assertEqual(self.quantidade(), 1)

        card = self.post("entrada", ENTRADA)[-2][1]
        self.assertEqual(card["props"]["possiveisDuplicados"][0]["lancamentoId"], chave)
        self.assertEqual(decidir(decisao="mesma", candidato="outra"), 422)
        self.assertEqual(decidir(decisao="mesma", candidato=chave), 200)
        self.assertEqual(self.quantidade(), 1)
        self.post("entrada", ENTRADA)
        self.assertEqual(decidir(decisao="nova"), 200)
        self.assertEqual(self.quantidade(), 2)

    def test_revisao_atualizada_e_concorrencia(self):
        self.post("entrada", EXPLICITA)
        self.post("entrada", {"contaOuCartaoId":"pix-local"})
        rota = "/decidir/" + self.id
        pedido = json.dumps(dict(decisao="nova", correcoes=ENTRADA))
        for _ in range(2):
            self.assertEqual(self.http("POST", rota, pedido)[0], 409)
        self.assertEqual(self.quantidade(), 1)
        props = self.estado()["componente"]["props"]
        self.assertEqual(len(props["possiveisDuplicados"]), 1)
        self.assertEqual(props["versao"], 1)
        inicio = Barrier(4, timeout=5)
        def enviar(_):
            inicio.wait()
            return self.http("POST", rota, json.dumps(dict(decisao="nova", versao=1)))
        with ThreadPoolExecutor(max_workers=4) as pool:
            respostas = list(pool.map(enviar, range(4)))
        self.assertEqual(len(set(respostas)), 1)
        self.assertEqual(respostas[0][0], 200)
        self.assertEqual(self.quantidade(), 2)
        self.assertEqual(self.http("POST", rota, pedido)[0], 409)

    def test_regra_futura(self):
        def decidir(**pedido):
            status, _, corpo = self.http("POST", "/decidir/"+self.id, json.dumps(pedido))
            self.assertEqual(status, 200)
            return json.loads(corpo)

        dados = dict(ENTRADA, descricao="Loja Central")
        self.post("entrada", dados)
        anterior = "entrada:" + self.id
        pedido = dict(decisao="nova", regra="atualizar", correcoes={"categoriaId":"Outros"})
        recibo = decidir(**pedido)
        self.assertEqual(decidir(**pedido), recibo)
        self.post("entrada", {"contaOuCartaoId":"pix-local"})
        consulta = decidir(decisao="consultar", correcoes=dict(dados, data="2026-07-01"))
        self.assertEqual(consulta["componente"]["props"]["categoriaRegra"], "Outros")
        self.assertEqual(self.quantidade(), 1)
        decidir(decisao="nova", versao=1, regra="atualizar", correcoes={"categoriaId":"Saúde"})
        dados["data"] = "2026-07-10"
        cartao = self.post("entrada", dados)[-2][1]
        self.assertEqual(cartao["props"]["sugestoes"]["categoriaId"], "Saúde")
        decidir(decisao="nova", regra="desativar", correcoes={"categoriaId":"Outros"})
        futuro = self.post("entrada", dict(dados, data="2026-07-20"))[-2][1]
        self.assertNotIn("categoriaRegra", futuro["props"])
        with Livro(self.banco) as livro:
            self.assertEqual(livro.obter(anterior).categoria, "Outros")
        self.assertEqual(self.quantidade(), 3)

    def test_elegibilidade(self):
        for entrada in (ENTRADA, {"texto":"Padaria Sol | 45,90 ou 50,00 | 24/06/2026 | Pix"},
                        {"texto":"Padaria Sol | 45,90 | 24/06/2026 | "},
                        {"texto":"Padaria Sol | 45,90 | 31/02/2026 | Pix"},
                        {"texto":"Loja | 45,90 | 24/06/2026 | Pix"}):
            self.assertEqual(self.post("entrada", entrada)[-2][1]["nome"], "TransactionConfirmCard")
        self.assertEqual(self.quantidade(), 0)
        with Livro(self.banco) as livro, livro.db:
            livro.db.execute("UPDATE regras_categoria SET automatica=0")
        self.assertEqual(self.post("entrada", EXPLICITA)[-2][1]["nome"], "TransactionConfirmCard")
        self.assertEqual(self.quantidade(), 0)

    def test_ativar_e_desfazer(self):
        self.post("entrada", dict(ENTRADA, descricao="Loja Central"))
        pedido = dict(decisao="nova", regra="automatizar", correcoes={"categoriaId":"Outros"})
        self.assertEqual(self.http("POST", "/decidir/"+self.id, json.dumps(pedido))[0], 200)
        entrada = {"texto":"Loja Central | R$ 1.000.000,01 | 30/06/2026 | Pix"}
        c = self.post("entrada", entrada)[-2][1]
        self.assertEqual(c["nome"], "SilentToast")
        ident = self.id
        referencia = json.dumps(dict(referenciaDesfazer=c["props"]["referenciaDesfazer"]))
        self.assertEqual(self.post("entrada", entrada, ident=ident)[-2][1], c)
        self.assertEqual(self.post("entrada", entrada)[-2][1]["nome"], "TransactionConfirmCard")
        self.assertEqual(self.http("POST", "/desfazer/"+self.id, referencia)[0], 409)
        def total():
            return self.post("relatorio", {"competencia":"2026-06"})[-2][1]["props"]["despesasCentavos"]
        self.assertEqual(total(), 100004591)
        for _ in range(2):
            status, _, corpo = self.http("POST", "/desfazer/"+ident, referencia)
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(corpo)["estado"], "encerrado")
            self.assertEqual(total(), 4590)
        self.assertEqual(self.post("entrada", entrada)[-2][1]["nome"], "SilentToast")

    def test_edicao_parcelamento(self):
        from datetime import datetime, date
        from competencia import Dados, Natureza
        with Livro(self.banco) as livro:
            compra = Dados(Natureza.DESPESA, 30000, date(2001,1,1), "2001-01")
            livro.gravar_compra("Teste", compra, 3, datetime.now())
        self.assertEqual(self.http("GET", "/parcelamentos")[0], 200)
        def enviar(dados, esperado=200):
            status, _, raw = self.http("POST", "/parcelamentos", json.dumps(dados))
            self.assertEqual(status, esperado)
            return json.loads(raw)
        self.assertEqual(enviar({})[0]["total"], 30000)
        pedido = dict(compra="Teste", banco="principal", total=20001, quantidade=2)
        previa = enviar(pedido)
        self.assertEqual(previa["previa"][0]["valor"], 10001)
        self.assertEqual(enviar({})[0]["total"], 30000)
        pedido["versao"] = previa["versao"]
        self.assertTrue(enviar(pedido)["confirmado"])
        enviar(pedido, 422)
        self.assertEqual(enviar({})[0]["total"], 20001)

    def test_relatorio_mudanca_de_ciclo(self):
        from datetime import datetime, date
        from competencia import Dados, Natureza
        with Livro(self.banco) as livro:
            compra = Dados(Natureza.DESPESA, 10000, date(2026,6,29), "2026-06")
            livro.gravar_compra("Loja", compra, 1, datetime.now())
        self.assertEqual(self.http("GET", "/?relatorio")[0], 200)
        lote = token_hex(16)
        raw = b"data,descricao,valor\n2026-06-29,Loja,101.00"
        self.http("POST", "/lote/"+lote, raw, {"X-Documento":"fatura", "X-Origem":"Azul",
                                                "X-Competencia":"2026-07"})
        self.fila.get(timeout=3)
        self.id = lote
        linha, = self.estado()["componente"]["props"]["linhas"]
        self.assertIn("2026-06", linha["opcoes"][1])
        pedido = json.dumps(dict(loteId=lote, linhaId=linha["linhaId"], opcao=1))
        status, _, resposta = self.http("POST", "/previa-relatorio", pedido)
        self.assertEqual(status, 200)
        previa = json.loads(resposta)["props"]
        self.assertEqual(previa["despesasCentavos"], 10000)
        self.assertEqual(previa["divergencias"][0]["valorCobradoCentavos"], 10100)
        self.post("confirmar", dict(excluir=[], decisoes={linha["linhaId"]:1}), ident=lote)
        self.assertEqual(self.http("POST", "/previa-relatorio", pedido)[0], 422)
        for mes, esperado in (("2026-06", 0), ("2026-07", 10100)):
            card = self.post("relatorio", dict(competencia=mes))[-2][1]
            self.assertEqual(card["props"]["despesasCentavos"], esperado)
            self.assertEqual(card["props"]["divergencias"], [])

    def test_dividas(self):
        from datetime import date, datetime
        from competencia import Natureza
        with Livro(self.banco) as livro:
            livro.incluir(Natureza.EMPRESTIMO, "teste", 95000, date(2001,1,1), "Pix", datetime.now())
        self.assertEqual(self.http("GET", "/dividas")[0], 200)
        def enviar(pedido, esperado=200):
            status, _, corpo = self.http("POST", "/dividas", json.dumps(pedido))
            self.assertEqual(status, esperado)
            return json.loads(corpo)
        entrada, = enviar({})["livres"]
        criar = dict(acao="criar", nome="Teste", chave=entrada["chave"], dia=entrada["dia"],
                     recebido=95000, principal=100000, condicoes="Parcelas mensais")
        enviar(criar, 422)
        contrato, = enviar(dict(criar, confirmado=True))["contratos"]
        self.assertEqual(contrato["saldo"], 100000)
        pagar = dict(acao="pagar", contrato=contrato["id"], referencia=token_hex(16), versao=0,
                     dia="2001-02-01", total=23500, amortizacao=20000, juros=3000, encargos=500)
        self.assertEqual(enviar(pagar)["contratos"][0]["saldo"], 80000)
        self.assertEqual(len(enviar(pagar)["contratos"][0]["pagamentos"]), 1)
        self.assertEqual(self.post("relatorio", dict(competencia="2001-01"))[-2][1]["props"]["receitasCentavos"], 0)

    def test_central_importacao(self):
        def carregar():
            self.id = token_hex(16)
            raw = b"data,descricao,valor\n2001-01-03,Pagamento de fatura,-10.00\n2001-01-01,Padaria,-10.00"
            _, _, corpo = self.http("POST", "/lote/"+self.id, raw,
                                     {"X-Documento":"extrato","X-Origem":"Teste"})
            self.assertIn("event: fim", corpo)
            self.fila.get(timeout=3)
            return self.estado()["componente"]["props"]
        a,b = carregar()["linhas"]
        self.assertIn("Pagamento de fatura", a["opcoes"][0])
        self.assertEqual(b["categoria"], "Alimentação")
        pedido = {"excluir": [], "decisoes": {a["linhaId"]:0}, "categorias": {b["linhaId"]:"Lanche"}}
        self.post("confirmar", pedido, ident=self.id)
        self.assertEqual(self.quantidade(), 2)
        self.assertEqual(carregar()["quantidadeConfirmadas"], 2)
        with Livro(self.banco) as livro:
            self.assertEqual(livro.resumo("2001-01"), (1000,1))

    def test_colunas_sugeridas(self):
        ident = token_hex(16)
        raw = b"Merchant name BR,Posted date local,Transaction amount BRL,Running balance\nLoja,2026-06-12,-19.90,400.00\n"
        status, _, corpo = self.http("POST","/lote/"+ident,raw,
                                     {"X-Documento":"extrato","X-Origem":"Conta"})
        self.assertEqual(status,200)
        self.assertIn("event: fim",corpo)
        self.fila.get(timeout=3)
        self.id = ident
        props = self.estado()["componente"]["props"]
        self.assertTrue(props["conferirColunas"])
        self.assertEqual(props["linhas"][0]["valorCentavos"],1990)
        with self.assertLogs("chattune.sse"):
            self.assertEqual(self.post("confirmar",[],ident=ident)[-1][0],"erro")
        self.assertEqual(self.quantidade(),0)
        self.post("confirmar",{"conferiuColunas":True,"excluir":[]},ident=ident)
        self.assertEqual(self.quantidade(),1)

    def test_fluxos(self):
        for rota, dados, nome in [
            ("entrada",{}, "TransactionConfirmCard"),
            ("entrada",dict(ENTRADA,valorCentavos=0),"GuardrailGateModal"),
            ("relatorio",dict(competencia="2026-06"),"MonthlyReportCard"),
            ("lote",CSV,"BatchReviewDrawer"),("entrada",EXPLICITA,"SilentToast")]:
            c=self.post(rota,dados)[-2][1]
            self.assertEqual(c["nome"],nome)
            self.assertNotIn("draft_id",c["props"])
            self.assertEqual(self.quantidade(),int(nome=="SilentToast"))
        self.post("entrada",ENTRADA,"lento")
        self.assertGreater(self.medida["completa"],200)

    def test_quedas(self):
        self.assertEqual(self.post("entrada",EXPLICITA,"queda"),[])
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
        self.post("confirmar",[linhas[-1]["linhaId"]],ident=self.id)
        self.assertEqual(self.quantidade(),40)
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
                if rota == "entrada":
                    from datetime import date, timedelta
                    dia = date(2024,1,1)+timedelta(days=4*i)
                    dados = {"texto": f"Padaria Sol | 45,90 | {dia:%d/%m/%Y} | Pix"}
                eventos = self.post(rota,dados)
                if rota == "entrada":
                    self.assertEqual(eventos[-2][1]["nome"], "SilentToast")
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
        nome = "medicoes-CTUNE-18.json" if "--ctune-18" in sys.argv else "medicoes-sse.json"
        Path(__file__).with_name(nome).write_text(json.dumps(saida,indent=2)+"\n")
        self.assertLessEqual(saida["lote"]["p95"],400)
        self.assertLess(saida["entrada"]["p95"],200)


if __name__=="__main__":
    unittest.main(argv=[sys.argv[0]],verbosity=2)
