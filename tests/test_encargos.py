import unittest
from encargos import recalcular, identificar, diferenca_transferencia, conferir_composicao


class Encargos(unittest.TestCase):
    def test_separacao(self):
        for termo, tipo in [('IOF de atraso','imposto'), ('Tarifa de saque','tarifa'),
                            ('Juros de mora','juros'), ('Multa por atraso','multa')]:
            with self.subTest(tipo=tipo):
                item = identificar(termo, credito=False)
                self.assertEqual(item.tipos, (tipo,))
                self.assertEqual(item.sentido, 'cobranca')
                self.assertTrue(identificar(termo, credito=True).revisar)
                self.assertEqual(identificar('Restituição de '+termo, credito=True).sentido, 'restituicao')

    def test_sem_inferencia_indevida(self):
        for texto in ['Acordo em atraso','Parcelamento de fatura','Pix Serviços','Adiantamento de salário']:
            self.assertIsNone(identificar(texto, credito=False))
        for texto in ['Sem juros','Juros e multa','Estorno de tarifa','Taxa de juros']:
            self.assertTrue(identificar(texto, credito=False).revisar)

    def test_conferencia(self):
        self.assertEqual(diferenca_transferencia(50000,49500), 500)
        self.assertEqual(diferenca_transferencia(49500,50000), -500)
        self.assertEqual(conferir_composicao(10200,10000,imposto=50,juros=150), 0)
        self.assertEqual(conferir_composicao(10199,10000,imposto=50,juros=150), -1)
        with self.assertRaises(ValueError):
            conferir_composicao(100,100,juros=-1)


class PreviaContratual(unittest.TestCase):
    regra = dict(versao="v1", tipo="juros", base=10000, vencimento="2026-01-01",
                 ate="2026-01-21", carencia=0, regime="simples", taxa="1,5",
                 periodo=10, arredondamento="meio_acima", pagamentos=[])

    def calcular(self, **campos):
        return recalcular(dict(self.regra, **campos))

    def test_carencia_e_pagamento(self):
        resultado = self.calcular(carencia=2, pagamentos=[dict(data="2026-01-11", valor=5000)],
                                  cobrado=196)
        self.assertEqual(resultado, dict(versao="v1", tipo="juros", dias=18,
                                         estimativa=195, cobrado=196, diferenca=1))
        for ate in ("2025-12-31", "2026-01-01", "2026-01-03"):
            self.assertEqual(self.calcular(ate=ate, carencia=2)["estimativa"], 0)

    def test_composto(self):
        self.assertEqual(self.calcular(regime="composto", taxa="10")["estimativa"], 2100)
        parcial = [dict(data="2026-01-11", valor=5000)]
        self.assertEqual(self.calcular(regime="composto", taxa="10",
                                      pagamentos=parcial)["estimativa"], 1600)
        with self.assertRaises(ValueError):
            self.calcular(regime="composto", ate="2026-01-20")

    def test_unicos(self):
        parcial = [dict(data="2026-01-01", valor=2500)]
        self.assertEqual(self.calcular(tipo="multa", regime="unico", periodo=None,
                         pagamentos=parcial, taxa="2")["estimativa"], 150)
        fixo = dict(regime="fixo", periodo=None, taxa=None, fixo=333)
        self.assertEqual(self.calcular(**fixo)["estimativa"], 333)
        self.assertEqual(self.calcular(**fixo, carencia=20)["estimativa"], 0)

    def test_precisao(self):
        for modo, esperado in (("meio_acima", 3), ("meio_par", 2), ("truncar", 2)):
            self.assertEqual(self.calcular(taxa="0.0125", arredondamento=modo)["estimativa"],
                             esperado)
        self.assertEqual(self.calcular(taxa="0.012499999999")["estimativa"], 2)
        self.assertEqual(self.calcular(taxa="0", cobrado=0)["diferenca"], 0)

    def test_ausencias_e_erros(self):
        for k in self.regra:
            copia = self.regra.copy()
            del copia[k]
            with self.subTest(campo=k), self.assertRaisesRegex(ValueError, k):
                recalcular(copia)
        for campos in (dict(taxa=1.1), dict(taxa="-1"), dict(periodo=0), dict(base=True),
                       dict(pagamentos=[dict(data="2026-01-12", valor=10001)]),
                       dict(pagamentos=[dict(data="2026-01-22", valor=100)]),
                       dict(arredondamento="outro"), dict(regime="mensal")):
            with self.subTest(**campos), self.assertRaises(ValueError):
                self.calcular(**campos)
