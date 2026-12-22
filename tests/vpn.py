"""Servidor temporário de homologação. Executar somente no contêiner de teste."""
import json
import os
import ssl
from pathlib import Path
from threading import Lock

import previa_https as pdf
from sse import HTTP, Servidor, Livro


class VPN(Servidor):
    def server_bind(self):
        self.server_address = (("127.0.0.1", 18443) if os.getenv("CTUNE_ENSAIO") == "1"
                               else ("10.44.0.4", 8443))
        super().server_bind()

    def service_actions(self):
        if trava_pdf.acquire(blocking=False):
            try:
                pdf.lotes.limpar()
            finally:
                trava_pdf.release()


trava_pdf = Lock()


class Teste(HTTP):
    responder = pdf.Previa.responder

    def bancos_parcelas(self):
        return {**super().bancos_parcelas(), "referencia": pdf.lotes.banco}

    def do_POST(self):
        if self.path in ("/previa", "/confirmar", "/estado"):
            with trava_pdf:
                return pdf.Previa.do_POST(self)
        super().do_POST()

    def do_GET(self):
        if self.path == "/pdf":
            return self.responder("text/html", Path("tests/previa.html").read_bytes())
        if self.path == "/fatura.csv":
            linhas = ["cartao,id,data,competencia,descricao,valor"]
            for i in range(40):
                nome = "Estorno" if i == 39 else "Compra"
                linhas.append(f"teste,id{i},2026-06-24,2026-06,{nome},1.00")
            return self.resposta("text/csv", ("\n".join(linhas)+"\n").encode())
        super().do_GET()


if __name__ == "__main__":
    os.umask(0o077)
    pdf.tamanho, permitido = json.loads(Path("permitido.json").read_text())
    banco_pdf = Path("/tmp/ctune44.db")
    if not banco_pdf.exists() and Path("inicial.db").is_file():
        banco_pdf.write_bytes(Path("inicial.db").read_bytes())
    pdf.lotes = pdf.Lotes(banco_pdf, permitido)
    banco = Path("/tmp/teste.db")
    if not banco.exists() and Path("importacao.db").is_file():
        banco.write_bytes(Path("importacao.db").read_bytes())
    with Livro(banco):
        pass
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain("cert.pem", "key.pem")
    with VPN(banco, handler=Teste) as servidor:
        servidor.socket = tls.wrap_socket(servidor.socket, server_side=True)
        servidor.serve_forever()
