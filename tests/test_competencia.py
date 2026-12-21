import csv
import unittest
from datetime import date, datetime, timedelta, timezone
from tempfile import TemporaryDirectory
from decimal import Decimal
from pathlib import Path

from competencia import Dados, Livro, Natureza, competencia

CRIACAO = datetime(2026, 9, 1)


class TestCompetencia(unittest.TestCase):
    def test_matriz(self):
        with Path(__file__).with_name("CTUNE-7.csv").open() as arquivo:
            for r in csv.DictReader(arquivo):
                with self.subTest(caso=r["caso"]):
                    livro = self.enterContext(Livro())
                    dia = date.fromisoformat(r["operacao"])
                    valor = int(r["centavos_esperados"])
                    self.assertEqual(Decimal(r["valor_brl"]) * 100, valor)
                    livro.incluir(Natureza.DESPESA, "a", valor, dia, r["meio"], CRIACAO,
                                  int(r["dia_fechamento"] or 0))
                    if r["competencia_confirmada"]:
                        livro.confirmar("a", Dados(Natureza.DESPESA, valor, dia, r["competencia_confirmada"]), livro.novo_envio())
                    self.assertEqual(livro.resumo(r["competencia_esperada"]),
                                     (valor, int(r["ocorrencias_esperadas"])))

    def test_calendario_civil_completo(self):
        for ano in (2026, 2028):
            dia = date(ano, 1, 1)
            while dia.year == ano:
                atual = dia.isoformat()[:7]
                proximo = (dia.replace(day=1) + timedelta(days=31)).isoformat()[:7]
                ultimo = (dia + timedelta(days=1)).month != dia.month
                for meio in ("Pix", "debito"):
                    self.assertEqual(competencia(dia, meio), atual)
                for fechamento in range(1, 32):
                    esperado = proximo if ultimo or dia.day >= fechamento else atual
                    self.assertEqual(competencia(dia, "credito", fechamento), esperado,
                                     (dia, fechamento))
                dia += timedelta(days=1)

    def test_ciclo_persistido_e_reenvio(self):
        pasta = self.enterContext(TemporaryDirectory(dir=Path(__file__).parent))
        banco = Path(pasta) / "competencia.sqlite"
        criacao = datetime(2026, 9, 30, 23, 59, tzinfo=timezone(timedelta(hours=-3)))
        oficial = Dados(Natureza.DESPESA, 4590, date(2026, 6, 25), "2026-07")
        with Livro(banco) as livro:
            original = livro.incluir(Natureza.DESPESA, "a", 4590, date(2026, 6, 24),
                                     "credito", criacao, 25)
            livro.editar("a", categoria="Alimentação", descricao="Compra")
            self.assertEqual(livro.resumo("2026-06"), (4590, 1))
        for _ in range(2):
            with Livro(banco) as livro:
                livro.confirmar("a", oficial, livro.novo_envio())
        with Livro(banco) as livro:
            item = livro.obter("a")
            self.assertEqual(item.dados, oficial)
            self.assertEqual(item.anterior, original.dados)
            self.assertEqual(item.created_at.isoformat(), criacao.isoformat())
            self.assertEqual((item.categoria, item.descricao), ("Alimentação", "Compra"))
            self.assertEqual(livro.resumo("2026-06"), (0, 0))
            self.assertEqual(livro.resumo("2026-07"), (4590, 1))
            self.assertEqual(livro.resumo("2026-09"), (0, 0))
            self.assertEqual([r["evento"] for r in livro.historico("a")],
                             ["edicao", "confirmacao"])

    def test_troca_e_reenvio(self):
        livro = self.enterContext(Livro())
        original = livro.incluir(Natureza.DESPESA, "a", 4590, date(2026, 6, 24), "credito", CRIACAO, 25)
        self.assertEqual(livro.resumo("2026-06"), (4590, 1))
        oficial = Dados(Natureza.DESPESA, 4590, date(2026, 6, 25), "2026-07")
        for _ in range(2):
            item = livro.confirmar("a", oficial, livro.novo_envio())
            self.assertEqual(item.anterior, original.dados)
            self.assertEqual(item.dados, oficial)
            self.assertEqual(item.created_at, CRIACAO)
            self.assertEqual(livro.resumo("2026-06"), (0, 0))
            self.assertEqual(livro.resumo("2026-07"), (4590, 1))

    def test_separa_gastos_iguais(self):
        livro = self.enterContext(Livro())
        for chave in ("a", "b"):
            livro.incluir(Natureza.DESPESA, chave, 1, date(2026, 3, 1), "Pix", CRIACAO)
        self.assertEqual(livro.resumo("2026-03"), (2, 2))

    def test_sem_rascunho(self):
        livro = self.enterContext(Livro())
        with self.assertRaisesRegex(ValueError, "transaction_date, centavos"):
            livro.incluir(Natureza.DESPESA, "a", None, None, "Pix", CRIACAO)
        for valor in (True, 45.9, "4590"):
            with self.assertRaises(ValueError):
                livro.incluir(Natureza.DESPESA, "a", valor, date.today(), "Pix", CRIACAO)
        livro.incluir(Natureza.DESPESA, "a", 4590, date(2026, 6, 25), "Pix", CRIACAO)

    def test_fechamento_invalido(self):
        for dia in (None, 0, 32, True):
            with self.assertRaises(ValueError):
                competencia(date(2026, 2, 1), "credito", dia)

    def test_datas_invalidas_nao_gravam(self):
        with Livro() as livro:
            for dia, criacao in [(CRIACAO, CRIACAO), (date(2026, 6, 25), None)]:
                with self.assertRaises(ValueError):
                    livro.incluir(Natureza.DESPESA, "a", 4590, dia, "Pix", criacao)
            for mes in ("2026-13", "2026-00", "2026-6"):
                with self.assertRaises(ValueError):
                    Dados(Natureza.DESPESA, 4590, date(2026, 6, 25), mes)
            with self.assertRaises(KeyError):
                livro.obter("a")
