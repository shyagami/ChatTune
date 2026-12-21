from datetime import date, datetime
import unittest

from avulsa import RevisaoAvulsa
from competencia import Livro, Natureza


class TestAvulsa(unittest.TestCase):
    def setUp(self):
        self.livro = self.enterContext(Livro())
        self.agora = datetime(2026, 6, 25)
        self.livro.incluir(Natureza.DESPESA, "original", 4590, date(2026, 6, 24),
                           "Pix", self.agora)
        self.original = self.livro.obter("original")
        sugestoes = dict(descricao="Padaria Sol", valorCentavos=4590, contaOuCartaoId="pix-local")
        self.revisao = RevisaoAvulsa.consultar(self.livro, sugestoes, ["original"])

    def test_abandono(self):
        props = self.revisao.previa()["props"]
        self.assertEqual(props["faltantes"], ["data"])
        self.assertEqual(props["sugestoes"]["valorCentavos"], 4590)
        self.assertEqual(props["possiveisDuplicados"][0]["lancamentoId"], "original")
        self.revisao.fechar()
        with self.assertRaises(ValueError):
            self.revisao.confirmar(self.livro, "nova", self.agora, correcoes={"data":"2026-06-24"})
        self.assertEqual(self.livro.db.total_changes, 1)

    def test_mesma(self):
        for chave in (None, "outra"):
            with self.assertRaises(ValueError):
                self.revisao.confirmar(self.livro, "mesma", self.agora, candidato=chave)
        chave = self.revisao.confirmar(self.livro, "mesma", self.agora, candidato="original")
        self.assertEqual(self.livro.obter(chave), self.original)
        self.assertEqual(self.livro.resumo("2026-06"), (4590, 1))

    def test_candidato_alterado(self):
        self.livro.editar("original", descricao="Outra loja")
        with self.assertRaises(ValueError):
            self.revisao.confirmar(self.livro, "mesma", self.agora, candidato="original")

    def test_nova(self):
        for campos in ({}, {"data":"2026-06-24","valorCentavos":0}, {"data":"2026-02-30"},
                       {"data":"2026-06-24","contaOuCartaoId":"credito"}):
            with self.assertRaises(ValueError):
                self.revisao.confirmar(self.livro, "nova", self.agora, correcoes=campos)
        self.assertEqual(self.livro.resumo("2026-06"), (4590, 1))
        campos = dict(data="2026-06-24", categoriaId="Alimentação")
        chave = self.revisao.confirmar(self.livro, "nova", self.agora, correcoes=campos)
        self.assertEqual(self.livro.obter(chave).categoria, "Alimentação")
        self.assertEqual(self.livro.obter("original"), self.original)
        with self.assertRaises(ValueError):
            self.revisao.confirmar(self.livro, "nova", self.agora, correcoes=campos)
        self.assertEqual(self.livro.resumo("2026-06"), (9180, 2))
