import csv
import unittest
from datetime import date, datetime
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
                        livro.confirmar("a", Dados(Natureza.DESPESA, valor, dia, r["competencia_confirmada"]))
                    self.assertEqual(livro.resumo(r["competencia_esperada"]),
                                     (valor, int(r["ocorrencias_esperadas"])))

    def test_troca_e_reenvio(self):
        livro = self.enterContext(Livro())
        original = livro.incluir(Natureza.DESPESA, "a", 4590, date(2026, 6, 24), "credito", CRIACAO, 25)
        self.assertEqual(livro.resumo("2026-06"), (4590, 1))
        oficial = Dados(Natureza.DESPESA, 4590, date(2026, 6, 25), "2026-07")
        for _ in range(2):
            item = livro.confirmar("a", oficial)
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
