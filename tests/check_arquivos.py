"""Amostras privadas da CTUNE-55, servidor local e base temporária. Sem imprimir conteúdo."""
from collections import Counter
from http.client import HTTPConnection
import json
from pathlib import Path
from secrets import token_hex
import sys
from tempfile import TemporaryDirectory
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from arquivos import movimentos
from competencia import Livro
from sse import Servidor

pasta = ROOT/".privado/ctune55"


def ler(nome):
    return (pasta/nome).read_bytes()


def enviar(rota, ident, raw, tipo, apelido):
    c = HTTPConnection(*servidor.server_address, timeout=10)
    try:
        c.request("POST", "/"+rota+"/"+ident, raw, {"X-ChatTune":"1","X-Documento":tipo,
                  "X-Origem":apelido,"X-Competencia":"2026-11"})
        resposta = c.getresponse()
        assert resposta.status == 200
        linhas = resposta.read().decode().splitlines()
        assert "event: fim" in linhas
        return json.loads(linhas[linhas.index("event: componente")+1][6:])
    finally:
        c.close()


def testar(nome, tipo, apelido, total, aceitas=None, duplicadas=None):
    ident = token_hex(16)
    c = enviar("lote", ident, ler(nome), tipo, apelido)
    if total is None:
        assert c["nome"] == "GuardrailGateModal" and "ZIP protegido" in c["props"]["mensagem"]
        return
    assert c["nome"] == "BatchReviewDrawer"
    props = c["props"]
    linhas = props["linhas"]
    assert len(linhas)+props["quantidadeConfirmadas"] == total
    fora = [r["linhaId"] for r in linhas if r["estado"]=="pendente"]
    if duplicadas is not None:
        assert sum("duplicidade" in r.get("motivoRevisao","") for r in linhas) == duplicadas
    if aceitas is not None:
        assert len(linhas)-len(fora) == aceitas
        enviar("confirmar",ident,json.dumps(fora),tipo,apelido)
    print(tipo, Path(nome).suffix, total, "linhas verificadas")


def comparar(nome):
    return Counter((i.dia, i.nome.strip().casefold(), i.valor)
                   for i in movimentos(ler(nome), True, ""))


assert comparar("10084.csv") == comparar("10083.ofx")
with TemporaryDirectory(dir=ROOT/".privado") as tmp:
    banco = Path(tmp)/"teste.db"
    with Servidor(banco) as servidor:
        Thread(target=servidor.serve_forever,daemon=True).start()
        try:
            for a,b,conta in [("10084.csv","10083.ofx","A"),("10083.ofx","10084.csv","B")]:
                testar(a,"fatura",conta,38,35)
                testar(b,"fatura",conta,38,0,35)
                testar(a,"fatura",conta,38,0)
            with Livro(banco) as livro:
                assert livro.resumo("2026-11")[1] == 70
            testar("10087.ofx","fatura","C",32,23)
            testar("10085.xlsx","extrato","D",29)
            testar("10088.pdf","extrato","E",10)
            testar("../fatura.pdf","fatura","F",14)
            testar("10086.zip","extrato","G",None)
        finally:
            servidor.shutdown()
