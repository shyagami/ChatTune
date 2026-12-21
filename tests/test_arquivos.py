from datetime import datetime
from io import BytesIO
from unittest import TestCase
from zipfile import ZipFile

from arquivos import ArquivoIncompativel, dinheiro, importar
from competencia import Livro
from revisao import Lote

FATURA = b'date,title,amount\n2026-11-03,Loja,"120,09"\n2026-11-04,Credito,"- 1.000,00"\n'
OFX = b"""OFXHEADER:100
VERSION:102
<OFX><CCSTMTRS><CURDEF>BRL<BANKTRANLIST>
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261103120000<TRNAMT>-120.09<FITID>1<MEMO>Loja</STMTTRN>
<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20261104<TRNAMT>1000.00<FITID>1<MEMO>Credito</STMTTRN>
</BANKTRANLIST></CCSTMTRS></OFX>"""


class TestArquivos(TestCase):
    def setUp(self):
        self.livro = self.enterContext(Livro())

    def abrir(self, raw, tipo="fatura", apelido="Cartão A"):
        formato, linhas = importar(raw, tipo, apelido, "2026-11")
        lote = Lote(self.livro, BytesIO(raw), formato, linhas)
        self.addCleanup(lote._descartar)
        return lote

    def confirmar(self, lote):
        lote.confirmar(list(lote.pendentes), datetime.now())

    def test_reenvio_e_concorrencia(self):
        a = self.abrir(FATURA)
        b = self.abrir(OFX)
        self.assertEqual(len(b.aceitas), 1)
        self.assertEqual(b.pendentes, {"2"})
        self.confirmar(a)
        with self.assertRaises(ValueError):
            self.confirmar(b)
        self.assertEqual(self.abrir(OFX).pendentes, {"1", "2"})
        self.assertEqual(self.abrir(FATURA).quantidade_confirmadas, 1)
        self.assertEqual(len(self.abrir(OFX, apelido="Cartão B").aceitas), 1)
        self.assertEqual(self.livro.resumo("2026-11"), (12009,1))

    def test_repeticoes_legitimas(self):
        linha = b'2026-11-03,Loja,90.00\n'
        raw = b'date,title,amount\n' + linha * 2
        self.confirmar(self.abrir(raw))
        self.assertEqual(self.abrir(raw).quantidade_confirmadas, 2)
        self.assertEqual(self.livro.resumo("2026-11"), (18000,2))

    def test_extrato_csv_e_ofx(self):
        csv = "Data;Descrição;Valor;Saldo\n01/11/2026;Saldo anterior;15,00;15,00\n03/11/2026;Loja;-120,09;10,00\n"
        ofx = OFX.replace(b"CCSTMTRS", b"STMTRS")
        self.confirmar(self.abrir(csv.encode("cp1252"), "extrato"))
        extrato = self.abrir(ofx, "extrato")
        self.assertEqual(extrato.pendentes, {"1"})
        self.confirmar(extrato)
        self.assertEqual(self.livro.relatorio("2026-11").receitas, 100000)
        self.assertEqual(self.livro.resumo("2026-11"), (12009,1))

    def test_zip_sem_extracao(self):
        raw = BytesIO()
        with ZipFile(raw, "w") as z:
            z.writestr("cartao.ofx", OFX)
        self.assertEqual(len(self.abrir(raw.getvalue()).aceitas), 1)

    def test_tipo_moeda_e_precisao(self):
        for invalido in (OFX.replace(b"BRL", b"USD"), OFX.replace(b"CCSTMTRS", b"STMTRS")):
            with self.assertRaises(ArquivoIncompativel):
                self.abrir(invalido)
        for invalido in ("1.234", "1,234", "10,0.1", "1,"):
            with self.assertRaises(ArquivoIncompativel):
                dinheiro(invalido)
        self.assertEqual(dinheiro("− R$ 1.234,09"), -123409)
