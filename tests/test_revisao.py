from datetime import date, datetime
from io import BytesIO
from pathlib import Path
import unittest

from competencia import Dados, Livro, Natureza, Relatorio
from importacao import Formato, Revisao, interpretar
from revisao import Linha, Lote, linhas_ofx

MES = "2026-06"
DIA = date(2026, 6, 15)
AGORA = datetime(2026, 6, 16)
OFX = Path(__file__).with_name("misto.ofx")


class TestRevisao(unittest.TestCase):
    def setUp(self):
        self.livro = self.enterContext(Livro())

    def abrir(self):
        arquivo = BytesIO(OFX.read_bytes())
        return Lote(self.livro, arquivo, Formato.OFX, linhas_ofx(arquivo, "teste", MES))

    def test_misto(self):
        lote = self.abrir()
        html = lote.responder("GET")
        self.assertIn('data-component="BatchReviewDrawer"', html)
        self.assertIn("Linha 1 — Revisão necessária — Possível estorno", html)
        self.assertIn('name="excluir" value="1"', html)
        self.assertNotIn("receita", html.lower())
        self.assertIn("despesa de R$ 45,90", html)
        with self.assertRaises(ValueError):
            lote.confirmar([], AGORA)
        self.assertFalse(lote.original.closed)
        self.assertEqual(self.livro.relatorio(MES), Relatorio(0, 0))
        self.assertIn("Lote confirmado", lote.responder("POST", b"excluir=1"))
        self.assertTrue(lote.original.closed)
        lote.confirmar(["1"], AGORA)
        self.assertEqual(self.livro.relatorio(MES), Relatorio(0, 4590))
        reenvio = self.abrir()
        self.assertIn("Linha 2 — Já confirmada", reenvio.previa())
        self.assertIn("Possível estorno", reenvio.previa())
        self.assertFalse(reenvio.aceitas)
        reenvio.confirmar(["1"], AGORA)
        self.assertTrue(reenvio.original.closed)
        self.assertEqual(self.livro.resumo(MES), (4590, 1))
        self.assertEqual(self.livro.relatorio(MES), Relatorio(0, 4590))
        self.assertEqual(self.livro.db.execute("SELECT count(*) FROM lancamentos").fetchone()[0], 1)

    def test_39_de_40(self):
        linhas = [Linha(str(i), {"valor": "1", "descricao": "Estorno" if i == 0 else "Venda"},
                        DIA, MES) for i in range(40)]
        for rodada in range(2):
            lote = Lote(self.livro, BytesIO(), Formato.CSV_EXTRATO, linhas)
            self.assertEqual(lote.previa().count("Já confirmada"), rodada * 39)
            self.assertEqual(lote.pendentes, {"1"})
            lote.confirmar(["1"], AGORA)
            self.assertTrue(lote.original.closed)
            self.assertEqual(self.livro.relatorio(MES), Relatorio(3900, 0))

    def test_conflito_apos_previa(self):
        linhas = [Linha(k, {"valor": "1"}, DIA, MES) for k in ("a", "b")]
        lote = Lote(self.livro, BytesIO(), Formato.CSV_EXTRATO, linhas)
        self.livro.gravar_aceitos([("b", Dados(Natureza.DESPESA, 100, DIA, MES))], AGORA)
        with self.assertRaises(ValueError):
            lote.confirmar([], AGORA)
        self.assertFalse(lote.original.closed)
        with self.assertRaises(KeyError):
            self.livro.obter("a")

    def test_credito(self):
        campos = {"TRNTYPE": "CREDIT", "TRNAMT": "100.00"}
        self.assertEqual(interpretar(Formato.OFX, campos, DIA, MES).natureza, Natureza.RECEITA)
        campos["MEMO"] = "Compra estornada"
        self.assertIsInstance(interpretar(Formato.OFX, campos, DIA, MES), Revisao)
