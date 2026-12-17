import unittest
from dataclasses import replace
from datetime import date, datetime

from competencia import Dados, Livro, Natureza
from parcelas import distribuir, parcelar


class TestParcelas(unittest.TestCase):
    def test_residuo_e_virada(self):
        compra = Dados(Natureza.DESPESA, 10000, date(2026, 11, 27), "2026-12")
        itens = parcelar(compra, 3)
        self.assertEqual([i.centavos for i in itens], [3334, 3333, 3333])
        self.assertEqual([i.billing_month for i in itens], ["2026-12", "2027-01", "2027-02"])
        self.assertEqual(sum(i.centavos for i in itens), compra.centavos)

    def test_previa_so_distribui_livres(self):
        fixas = {1: 10000, 3: 5000}
        self.assertEqual(distribuir(25001, 4, fixas), (10000, 5001, 5000, 5000))
        self.assertEqual(fixas, {1: 10000, 3: 5000})
        self.assertEqual(distribuir(900, 1, {1: 900}), (900,))
        for total, n in [(14999, 4), (25001, 2)]:
            with self.assertRaises(ValueError):
                distribuir(total, n, fixas)

    def test_divergencia_e_confirmacao(self):
        compra = Dados(Natureza.DESPESA, 30000, date(2026, 1, 10), "2026-01")
        itens = parcelar(compra, 3)
        with Livro() as livro:
            livro.gravar_aceitos(list(zip("abc", itens)), datetime(2026, 1, 11))
            cobranca = replace(itens[0], centavos=10100)
            self.assertEqual(livro.relatorio("2026-01").despesas, 10000)
            for _ in range(2):
                livro.confirmar("a", cobranca)
                self.assertEqual([livro.relatorio(i.billing_month).despesas for i in itens],
                                 [10100, 10000, 10000])
            self.assertEqual(livro.obter("a").anterior, itens[0])
            for chave in "bc":
                self.assertIsNone(livro.obter(chave).anterior)
