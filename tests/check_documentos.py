"""Integração local com JPEG, PDF rasterizado e receptor HTTP fictício."""
from datetime import date
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
from pathlib import Path
import sys
from threading import Thread
import unittest

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from documentos import Proposta, enviar_http
from importacao import Revisao, preparar_documento


def gerar(tipo, nome):
    imagem = Image.new("RGB", (1500, 480), "white")
    texto = ("Titular: Ana Exemplo\nConta: 12345\nSaldo: 800,00\n"
             f"15/06/2026 {nome} R$ 45,90")
    fonte = ImageFont.truetype("DejaVuSans.ttf", 60)
    ImageDraw.Draw(imagem).multiline_text((60, 35), texto, fill="black", font=fonte, spacing=24)
    arquivo = BytesIO()
    imagem.save(arquivo, "PDF" if tipo == "PDF" else "JPEG", resolution=200, quality=98)
    return arquivo.getvalue()


class Receptor(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.server.capturas.append((self.path, self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"categoria":"Alimentos"}')


class Integracao(unittest.TestCase):
    def test_fronteira(self):
        with HTTPServer(("127.0.0.1", 0), Receptor) as servidor:
            servidor.capturas = []
            worker = Thread(target=servidor.serve_forever, daemon=True)
            worker.start()

            def enviar(corpo):
                return enviar_http(HTTPConnection(*servidor.server_address, timeout=5), corpo)

            try:
                for tipo in ("PDF", "foto"):
                    with self.subTest(tipo=tipo):
                        servidor.capturas.clear()
                        itens = preparar_documento(tipo, gerar(tipo, "Padaria Sol"),
                                                   comerciais=("Padaria Sol",), transporte=enviar)
                        self.assertEqual(itens, [Proposta(date(2026, 6, 15), 4590,
                                                          "Padaria Sol", "Alimentos")])
                        self.assertEqual(servidor.capturas,
                                         [("/categorizar", b'{"descricao":"Padaria Sol"}')])
                        print(tipo, servidor.capturas)
                        servidor.capturas.clear()
                        itens = preparar_documento(tipo, gerar(tipo, "Padaria Sol Ana"),
                                                   comerciais=("Padaria Sol",), transporte=enviar)
                        self.assertEqual(itens, [Revisao("Higienização incerta")])
                        self.assertEqual(servidor.capturas, [])
                        print(tipo, "higienização incerta, zero requisições")
            finally:
                servidor.shutdown()
                worker.join()


if __name__ == "__main__":
    unittest.main()
