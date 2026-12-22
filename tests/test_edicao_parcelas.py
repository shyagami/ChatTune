from datetime import date, datetime
from unittest import TestCase
from dataclasses import replace
import json

from competencia import Dados, Livro, Natureza
from edicao_parcelas import editar, listar


class Edicao(TestCase):
    def setUp(self):
        self.livro = self.enterContext(Livro())
        compra = Dados(Natureza.DESPESA, 30000, date(2001, 12, 1), "2001-12")
        self.chaves = self.livro.gravar_compra("Teste", compra, 3, datetime.now())
        self.fixa = self.livro.confirmar(self.chaves[0], replace(compra, centavos=10100),
                                        self.livro.novo_envio())

    def test_ampliar_e_reduzir(self):
        p = editar(self.livro, "Teste", 30101, 4)
        self.assertEqual([i["valor"] for i in p["previa"]], [10100, 6667, 6667, 6667])
        self.assertEqual(listar(self.livro)[0]["quantidade"], 3)
        editar(self.livro, "Teste", 30101, 4, p["versao"])
        self.assertEqual(self.livro.resumo("2002-03"), (6667, 1))
        p = editar(self.livro, "Teste", 30001, 3)
        self.assertEqual([i["valor"] for i in p["previa"]], [10100, 9951, 9950])
        self.assertEqual(p["removidas"], 1)
        editar(self.livro, "Teste", 30001, 3, p["versao"])
        self.assertEqual(self.livro.obter(self.chaves[0]), self.fixa)
        self.assertEqual(self.livro.resumo("2002-03"), (0, 0))
        eventos = self.livro.db.execute("SELECT * FROM auditoria_parcelamentos ORDER BY id").fetchall()
        self.assertEqual(len(eventos), 2)
        self.assertEqual(eventos[0]["depois"], eventos[1]["antes"])
        self.assertEqual([i["centavos"] for i in json.loads(eventos[1]["depois"])], [10100,9951,9950])

    def test_desatualizada_e_incompativel(self):
        p = editar(self.livro, "Teste", 31000, 2)
        item = self.livro.obter(self.chaves[2])
        self.livro.confirmar(self.chaves[2], item.dados, self.livro.novo_envio())
        for total,n in [(31000,2),(10000,3),(-1,2)]:
            with self.assertRaises(ValueError):
                editar(self.livro, "Teste", total, n)
        with self.assertRaises(ValueError):
            editar(self.livro, "Teste", 31000, 4, p["versao"])
        self.assertEqual(listar(self.livro)[0]["total"], 30100)
