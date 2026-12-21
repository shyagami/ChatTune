"""Exercita o fluxo HTTPS em endereço local efêmero com SQLite descartável."""
import json
import ssl
from http.client import HTTPSConnection
from pathlib import Path
from threading import Thread
from tempfile import TemporaryDirectory
import previa_https as app
from lote_pdf import Lotes

root = Path(__file__).resolve().parents[1]
cert = root/".homologacao"
app.tamanho, digest = json.loads((cert/"permitido.json").read_text())
pdf = (root/".privado/fatura.pdf").read_bytes()
app.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
app.tls.load_cert_chain(cert/"cert.pem",cert/"key.pem")
ctx = ssl.create_default_context(cafile=cert/"cert.pem")
ctx.check_hostname = False  # O certificado da VPN é usado em loopback neste teste.


def post(path, pedido, status=200):
    c = HTTPSConnection(*servidor.server_address,context=ctx,timeout=10)
    try:
        c.request("POST",path,pedido if isinstance(pedido,bytes) else json.dumps(pedido),
                  {"X-ChatTune":"1"})
        r = c.getresponse()
        assert r.status == status, r.status
        if status==200:
            return json.loads(r.read())
    finally:
        c.close()


with TemporaryDirectory(dir=root/".privado") as pasta, app.Servidor(("127.0.0.1",0),app.Previa) as servidor:
    t = [0]
    app.lotes = Lotes(Path(pasta)/"pdf.db",digest,lambda:t[0])
    Thread(target=servidor.serve_forever,daemon=True).start()
    try:
        post("/previa",b"outro",422)
        d = post("/previa",pdf)
        consulta = {"token":d["token"]}
        t[0] = 86399
        assert post("/estado",consulta)["restante"]==1
        t[0] += 1
        post("/estado",consulta,410)
        post("/confirmar",consulta,410)
        d = post("/previa",pdf)
        consulta = {"token":d["token"]}
        linhas = [dict(id=i,tipo="Despesa" if v>0 else "Pagamento de fatura",
                       cat="Compras pessoais" if v>0 else "",conferiuGrupo=True)
                  for i,(_,nome,v) in enumerate(d["itens"]) if "parcelamento de fatura" not in nome.lower()]
        pedido = dict(consulta,mes=d["competencia"],linhas=linhas)
        r = post("/confirmar",pedido)
        assert post("/estado",consulta)["recibo"]==r==post("/confirmar",pedido)
        assert r["gravadas"]==13 and r["pendentes"]==1
        t[0]+=3600
        d = post("/previa",pdf)
        assert len(d["itens"])==1 and d["confirmadas"]==13
        print("HTTPS OK: expiração, recibo, idempotência e reenvio após 1 h simulada")
    finally:
        servidor.shutdown()
