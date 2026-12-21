"""Servidor temporário de homologação. Executar somente no contêiner de teste."""
import ssl
from pathlib import Path
from sse import HTTP, Servidor, Livro


class VPN(Servidor):
    def server_bind(self):
        self.server_address = ("10.44.0.4", 8443)
        super().server_bind()


class Teste(HTTP):
    def do_GET(self):
        if self.path == "/fatura.csv":
            linhas = ["cartao,id,data,competencia,descricao,valor"]
            for i in range(40):
                nome = "Estorno" if i == 39 else "Compra"
                linhas.append(f"teste,id{i},2026-06-24,2026-06,{nome},1.00")
            return self.resposta("text/csv", ("\n".join(linhas)+"\n").encode())
        super().do_GET()


if __name__ == "__main__":
    banco = Path("/tmp/teste.db")
    with Livro(banco):
        pass
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain("cert.pem", "key.pem")
    with VPN(banco, handler=Teste) as servidor:
        servidor.socket = tls.wrap_socket(servidor.socket, server_side=True)
        servidor.serve_forever()
