import unittest
from datetime import datetime
from unittest.mock import patch

from avulsa import RevisaoAlterada, RevisaoAvulsa
from competencia import Livro


class RegrasCategoria(unittest.TestCase):
    def setUp(self):
        self.livro = self.enterContext(Livro())
        self.agora = datetime(2026, 6, 1)
        self.original = self.gravar(1, "Outros", "atualizar")

    def abrir(self, dia, **campos):
        dados = dict(contaOuCartaoId="pix-local", descricao="Café Estação",
                     valorCentavos=900, data=f"2026-06-{dia:02d}")
        return RevisaoAvulsa.consultar(self.livro, dados | campos)

    def gravar(self, dia, categoria, regra):
        return self.abrir(dia).confirmar(self.livro, "nova", self.agora, regra=regra,
                                         correcoes={"categoriaId": categoria})

    def test_ciclo_sem_retroatividade(self):
        excecao = self.gravar(6, "Lazer", "manter")
        self.assertEqual(self.abrir(11).previa()["props"]["categoriaRegra"], "Outros")
        atualizada = self.gravar(11, "Alimentação", "atualizar")
        seguinte = self.abrir(16, descricao="  CAFE - estação ")
        self.assertEqual(seguinte.previa()["props"]["sugestoes"]["categoriaId"], "Alimentação")
        sugerida = seguinte.confirmar(self.livro, "nova", self.agora)
        ultima = self.gravar(21, "Viagem", "desativar")
        self.assertNotIn("categoriaId", self.abrir(26).previa()["props"]["sugestoes"])
        chaves = [self.original, excecao, atualizada, sugerida, ultima]
        self.assertEqual([self.livro.obter(k).categoria for k in chaves],
                         ["Outros", "Lazer", "Alimentação", "Alimentação", "Viagem"])

    def test_escopo_e_abandono(self):
        for campos in ({"contaOuCartaoId":"outra"}, {"descricao":"Café Estação Norte"}):
            self.assertNotIn("categoriaRegra", self.abrir(6, **campos).previa()["props"])
        r = self.abrir(1)
        with self.assertRaises(ValueError):
            r.confirmar(self.livro, "mesma", self.agora, candidato=self.original, regra="desativar")
        r.fechar()
        self.assertEqual(self.abrir(6).previa()["props"]["categoriaRegra"], "Outros")
        self.assertEqual(self.livro.resumo("2026-06"), (900,1))

    def test_conflito_de_regra(self):
        antiga = self.abrir(20)
        self.gravar(8, "Lazer", "atualizar")
        with self.assertRaises(RevisaoAlterada):
            antiga.confirmar(self.livro, "nova", self.agora, correcoes={"categoriaId":"Outros"},
                             regra="desativar")
        self.assertEqual(antiga.previa()["props"]["sugestoes"]["categoriaId"], "Lazer")
        self.assertEqual(self.livro.resumo("2026-06"), (1800,2))

    def test_falha_na_gravacao_desfaz_regra(self):
        with patch.object(self.livro, "_inserir", side_effect=ValueError("falha")):
            with self.assertRaisesRegex(ValueError, "falha"):
                self.gravar(6, "Lazer", "atualizar")
        self.assertEqual(self.abrir(6).previa()["props"]["categoriaRegra"], "Outros")
        self.assertEqual(self.livro.resumo("2026-06"), (900,1))
