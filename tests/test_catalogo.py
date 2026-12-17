import unittest
from catalogo import Componente, Medicao, montar, selecionar


def medir(*instantes):
    relogio = iter((1000 + ms) * 1_000_000 for ms in (0, *instantes))
    return Medicao(lambda: next(relogio))


class TestCatalogo(unittest.TestCase):
    def test_selecao(self):
        nomes = {"SilentToast", "TransactionConfirmCard", "BatchReviewDrawer",
                 "GuardrailGateModal", "MonthlyReportCard"}
        self.assertEqual({selecionar(c) for c in Componente}, nomes)
        for c in Componente:
            html = montar(selecionar(c), ["<exemplo>"])
            self.assertIn(f'data-component="{c.value}"', html)
            self.assertIn("&lt;exemplo&gt;", html)

    def test_interacao_local(self):
        html = montar("TransactionConfirmCard", ["Faltam data e valor"])
        self.assertIn('type="date"', html)
        self.assertIn('inputmode="decimal"', html)

    def test_invalido(self):
        for nome, dados in [("Outro", ["a"]), ("SilentToast", [1]), ("SilentToast", None)]:
            with self.assertRaises(ValueError):
                montar(nome, dados)

    def test_lote(self):
        m = medir(400, 600, 900)
        m.progresso()
        m.progresso()
        m.concluir()
        self.assertEqual(m.primeiro_ms, 400)
        self.assertEqual(m.progresso_ms, [400, 600])
        self.assertEqual(m.completa_ms, 900)

    def test_rapido(self):
        m = medir(175)
        m.concluir()
        self.assertIsNone(m.primeiro_ms)
        self.assertEqual(m.completa_ms, 175)
        self.assertLess(m.completa_ms, 200)

    def test_interrupcao_nao_e_conclusao(self):
        m = medir(100, 300)
        m.progresso()
        m.progresso()
        self.assertEqual(m.primeiro_ms, 100)
        self.assertIsNone(m.completa_ms)
