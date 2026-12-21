from datetime import date, datetime
from io import BytesIO
from pathlib import Path
import unittest
from unittest.mock import Mock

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
        self.assertIn("Já confirmadas: 1", reenvio.previa())
        self.assertNotIn("Linha 2", reenvio.previa())
        self.assertIn("Possível estorno", reenvio.previa())
        self.assertFalse(reenvio.aceitas)
        reenvio.confirmar(["1"], AGORA)
        self.assertTrue(reenvio.original.closed)
        self.assertEqual(self.livro.resumo(MES), (4590, 1))
        self.assertEqual(self.livro.relatorio(MES), Relatorio(0, 4590))
        self.assertEqual(self.livro.db.execute("SELECT count(*) FROM lancamentos").fetchone()[0], 1)

    def test_abandono(self):
        for automatico in (True, False):
            agora = 0
            timer = Mock()
            arquivo = BytesIO(OFX.read_bytes())
            lote = Lote(self.livro, arquivo, Formato.OFX, linhas_ofx(arquivo, "teste", MES),
                        relogio=lambda: agora, agendar=timer)
            timer.assert_called_once_with(86400, lote.expirar)
            timer.return_value.start.assert_called_once()
            agora = 86399
            self.assertIn("Possível estorno", lote.responder("GET"))
            self.assertFalse(arquivo.closed)
            agora = 86400
            if automatico:
                timer.call_args.args[1]()
                self.assertTrue(arquivo.closed)
            with self.assertRaises(TimeoutError):
                lote.confirmar(["1"], AGORA)
            with self.assertRaises(TimeoutError):
                lote.previa()
            self.assertTrue(arquivo.closed)
            self.assertFalse(lote.aceitas or lote.resumos or lote.pendentes)
            self.assertEqual(self.livro.relatorio(MES), Relatorio(0, 0))

    def test_39_de_40(self):
        linhas = [Linha(str(i), {"valor": "1", "descricao": "Estorno" if i == 0 else "Venda"},
                        DIA, MES) for i in range(40)]
        for rodada in range(2):
            agora = rodada * 3600
            lote = Lote(self.livro, BytesIO(b"original ficticio"), Formato.CSV_EXTRATO,
                        linhas, relogio=lambda: agora)
            self.assertIn(f"Já confirmadas: {rodada * 39}", lote.previa())
            self.assertEqual(len(lote.resumos), 40 - rodada * 39)
            self.assertEqual(lote.pendentes, {"1"})
            lote.confirmar(["1"], AGORA)
            self.assertTrue(lote.original.closed)
            self.assertFalse(lote.aceitas or lote.resumos)
            self.assertEqual(self.livro.db.execute("SELECT count(*) FROM lancamentos").fetchone()[0], 39)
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

    def test_documento_sem_saida(self):
        from importacao import preparar_documento
        for tipo in ("PDF", "foto"):
            resultado = preparar_documento(tipo, b"CPF ficticio | conta 123 | saldo 400")
            self.assertEqual(resultado, [Revisao("Documento ilegível ou formato não suportado")])
