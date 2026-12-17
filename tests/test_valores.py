import sqlite3
import unittest
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from competencia import Dados, Livro, Natureza, Relatorio
from importacao import Formato, Revisao, interpretar

DIA = date(2026, 6, 12)
MES = "2026-06"
CRIADO = datetime(2026, 6, 12, 15)


class TestValores(unittest.TestCase):
    def test_persistencia_e_relatorio(self):
        pasta = self.enterContext(TemporaryDirectory())
        arquivo = Path(pasta) / "teste.sqlite"
        esperado = "Receitas: R$ 200,00 | Despesas: R$ 100,00"
        with Livro(arquivo) as livro:
            livro.incluir(Natureza.DESPESA, "d", 10000, DIA, "Pix", CRIADO)
            livro.incluir(Natureza.RECEITA, "r", 20000, DIA, "Pix", CRIADO)
            self.assertEqual(livro.relatorio(MES).exibir(), esperado)
            livro.incluir(Natureza.TRANSFERENCIA, "t", 50000, DIA, "Pix", CRIADO)
            livro.incluir(Natureza.PAGAMENTO, "p", 25000, DIA, "debito", CRIADO)
        with Livro(arquivo) as livro:
            registros = livro.db.execute(
                "SELECT natureza, centavos, typeof(centavos) FROM lancamentos ORDER BY chave")
            self.assertEqual(list(map(tuple, registros)), [
                ("despesa", 10000, "integer"), ("pagamento_fatura", 25000, "integer"),
                ("receita", 20000, "integer"), ("transferencia", 50000, "integer")])
            self.assertEqual(livro.relatorio(MES).exibir(), esperado)
            self.assertEqual(livro.relatorio("2026-07"), Relatorio(0, 0))
            livro.incluir(Natureza.TARIFA, "f", 500, DIA, "Pix", CRIADO)
            self.assertEqual(livro.relatorio(MES), Relatorio(20000, 10500))

    def test_importar_e_reenviar(self):
        linhas = [
            ("d", Formato.OFX, {"TRNAMT": "-100.00", "TRNTYPE": "DEBIT"}),
            ("r", Formato.CSV_EXTRATO, {"valor": "+200,00"}),
            ("t", Formato.OFX, {"TRNAMT": "+500.00", "TRNTYPE": "XFER"}),
            ("p", Formato.CSV_FATURA, {"valor": "-250", "natureza": "pagamento_fatura"}),
            ("?", Formato.CSV_FATURA, {"valor": "-120,00"}),
        ]
        resultados = {k: interpretar(f, campos, DIA, MES) for k, f, campos in linhas}
        self.assertIsInstance(resultados["?"], Revisao)
        aceitos = [(k, v) for k, v in resultados.items() if isinstance(v, Dados)]
        with Livro() as livro:
            for _ in range(2):
                livro.gravar_aceitos(aceitos, CRIADO)
                self.assertEqual(livro.relatorio(MES), Relatorio(20000, 10000))
                self.assertEqual(livro.resumo(MES), (10000, 1))
                with self.assertRaises(KeyError):
                    livro.obter("?")

    def test_convencoes_distintas(self):
        for origem, natureza in [(Formato.CSV_FATURA, Natureza.DESPESA),
                                 (Formato.CSV_EXTRATO, Natureza.RECEITA)]:
            self.assertEqual(interpretar(origem, {"valor": "45,90"}, DIA, MES),
                             Dados(natureza, 4590, DIA, MES))

    def test_revisao_sem_gravacao_parcial(self):
        with Livro() as livro:
            for origem, campos in [
                (None, {"valor": "100"}),
                (Formato.OFX, {"TRNAMT": "-100", "TRNTYPE": "CREDIT"}),
                (Formato.OFX, {"TRNAMT": "+100", "TRNTYPE": "OTHER"}),
                (Formato.CSV_EXTRATO, {"valor": "-1,001"}),
                (Formato.CSV_EXTRATO, {"valor": "+5", "natureza": "despesa"}),
                (Formato.CSV_FATURA, {"valor": "-5"}),
            ]:
                pendente = interpretar(origem, campos, DIA, MES)
                self.assertIsInstance(pendente, Revisao)
                with self.assertRaises(ValueError):
                    livro.gravar_aceitos([("a", Dados(Natureza.RECEITA, 100, DIA, MES)),
                                          ("b", pendente)], CRIADO)
                self.assertEqual(livro.relatorio(MES), Relatorio(0, 0))

    def test_bloqueia_valor_assinado_e_natureza_ausente(self):
        with Livro() as livro:
            for natureza, valor in [(Natureza.DESPESA, -10000), (None, 20000)]:
                with self.assertRaises(ValueError):
                    livro.incluir(natureza, "a", valor, DIA, "Pix", CRIADO)
            with self.assertRaises(sqlite3.IntegrityError):
                livro.db.execute("""INSERT INTO lancamentos
                    (chave,natureza,centavos,transaction_date,billing_month,created_at)
                    VALUES ('x','despesa',-1,'2026-06-01','2026-06','2026-06-01')""")
