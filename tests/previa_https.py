import os
import json
import ssl
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from lote_pdf import Lotes


class Previa(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def responder(self, tipo, dados, status=200):
        self.send_response(status)
        self.send_header("Content-Type", tipo + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def do_GET(self):
        if self.path == "/":
            return self.responder("text/html", Path("previa.html").read_bytes())
        self.responder("text/plain", b"", 404)

    def do_POST(self):
        try:
            n = int(self.headers["Content-Length"])
            if self.headers.get("X-ChatTune") != "1" or not 0 < n <= max(tamanho,65536):
                raise ValueError
            if self.path == "/previa" and n == tamanho:
                resultado = lotes.abrir(self.rfile.read(n))
            elif self.path in ("/confirmar", "/estado"):
                pedido = json.loads(self.rfile.read(n))
                if self.path == "/confirmar":
                    resultado = lotes.confirmar(pedido)
                else:
                    resultado = lotes.consultar(pedido["token"])
            else:
                raise ValueError
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            return self.responder("text/plain", b"Pedido invalido ou lote desatualizado.", 422)
        except LookupError:
            return self.responder("text/plain", b"Revisao expirada.", 410)
        except Exception:
            return self.responder("text/plain", b"Consulte o estado do lote.", 500)
        self.responder("application/json", json.dumps(resultado).encode())


class Servidor(HTTPServer):
    def service_actions(self):
        lotes.limpar()

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(10)
        return tls.wrap_socket(sock, server_side=True), addr


if __name__ == "__main__":
    tamanho, permitido = json.loads(Path("permitido.json").read_text())
    os.umask(0o077)
    lotes = Lotes("/tmp/ctune44.db", permitido)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain("cert.pem", "key.pem")
    with Servidor(("10.44.0.4", 8443), Previa) as servidor:
        servidor.serve_forever()
