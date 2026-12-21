import unittest
from datetime import date, datetime
from io import BytesIO
from urllib.parse import urlencode

from competencia import Dados, Livro, Natureza
from importacao import Formato
from revisao import Linha, Lote, linhas_ofx


class TestImportacaoParcelas(unittest.TestCase):
    def setUp(self):
        self.livro = self.enterContext(Livro())
        self.dia = date(2026, 1, 10)
        compra = Dados(Natureza.DESPESA, 30000, self.dia, "2026-01")
        self.chaves = self.livro.gravar_compra("Loja <A>", compra, 3, datetime(2026, 1, 11))

    def ofx(self):
        original = BytesIO(b"""<OFX><STMTTRN><TRNTYPE>DEBIT</TRNTYPE>
            <DTPOSTED>20260212</DTPOSTED><TRNAMT>-101.00</TRNAMT>
            <FITID>123</FITID></STMTTRN></OFX>""")
        lote = Lote(self.livro, original, Formato.OFX, linhas_ofx(original, "cc", "2026-02"))
        self.addCleanup(lote._timer.cancel)
        return lote

    def test_vinculo_reenvio_e_reversao(self):
        lote = self.ofx()
        antigo = self.ofx()
        html = lote.responder("GET")
        for trecho in ("Loja &lt;A&gt;", "2/3", "Valor divergente", "R$ 100,00", "R$ 101,00"):
            self.assertIn(trecho, html)
        self.assertNotIn("1/3", html)
        campo = f"parcela_{lote.envio}_1=1".encode()
        for corpo in (b"", campo + b"0", campo + b"&" + campo):
            with self.assertRaises(ValueError):
                lote.responder("POST", corpo)
        self.assertEqual(self.livro.resumo("2026-02"), (10000, 1))
        for _ in range(2):
            lote.responder("POST", campo)
        reenvio = self.ofx()
        self.assertEqual(reenvio.quantidade_confirmadas, 1)
        reenvio.responder("POST")
        self.assertEqual([self.livro.resumo(f"2026-0{i}") for i in (1, 2, 3)],
                         [(10000, 1), (10100, 1), (10000, 1)])
        chave = self.chaves[1]
        self.assertEqual(len(self.livro.historico(chave)), 1)
        self.livro.desfazer(chave)
        with self.assertRaisesRegex(ValueError, "reenvio"):
            antigo.responder("POST", f"parcela_{antigo.envio}_1=1".encode())
        novo = self.ofx()
        novo.responder("POST", f"parcela_{novo.envio}_1=1".encode())
        self.assertEqual(self.livro.resumo("2026-02"), (10100, 1))

    def test_conflito_reverte_lote_e_permite_corrigir(self):
        linhas = [Linha(k, {"valor": valor}, self.dia, "2026-01")
                  for k, valor in zip("abc", ("101", "42", "7"))]
        lote = Lote(self.livro, BytesIO(), Formato.CSV_FATURA, linhas)
        self.addCleanup(lote._timer.cancel)

        def enviar(*valores):
            lote.responder("POST", urlencode({
                f"parcela_{lote.envio}_{i}": v for i, v in enumerate(valores, 1)
            }).encode())

        with self.assertRaises(ValueError):
            enviar("1", "1", "nova")
        self.assertEqual(self.livro.resumo("2026-01"), (10000, 1))
        self.assertFalse(self.livro.historico(self.chaves[0]))
        enviar("1", "nova", "nova")
        self.assertEqual(self.livro.resumo("2026-01"), (15000, 3))
