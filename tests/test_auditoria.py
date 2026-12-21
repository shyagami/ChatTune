from datetime import date, datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from competencia import Dados, Livro, Natureza


class Auditoria(unittest.TestCase):
    def test_ciclo(self):
        arquivo = Path(self.enterContext(TemporaryDirectory())) / "teste.db"
        with Livro(arquivo) as livro:
            original = livro.incluir(Natureza.DESPESA, "x", 10000, date(2026, 6, 24),
                                     "credito", datetime(2026, 8, 1), 25)
            oficial = Dados(Natureza.DESPESA, 10100, date(2026, 6, 25), "2026-07")
            envio = livro.novo_envio()
            for _ in range(2):
                livro.confirmar("x", oficial, envio)
            for campo in ("centavos", "transaction_date", "billing_month", "natureza"):
                with self.assertRaises(ValueError):
                    livro.editar("x", **{campo: None})
            livro.editar("x", categoria="Casa", descricao="Luz")
            antigo = livro.novo_envio()
        with Livro(arquivo) as livro:
            self.assertEqual(livro.resumo("2026-07"), (10100, 1))
            atual = livro.desfazer("x")
            self.assertEqual(atual.dados, original.dados)
            self.assertEqual(atual.created_at, original.created_at)
            self.assertEqual((atual.categoria, atual.descricao), ("Casa", "Luz"))
            self.assertEqual(livro.resumo("2026-07"), (0, 0))
            self.assertEqual(livro.resumo("2026-06"), (10000, 1))
            for ref in (envio, antigo):
                with self.assertRaisesRegex(ValueError, "reenvio"):
                    livro.confirmar("x", oficial, ref)
            with self.assertRaises(ValueError):
                livro.desfazer("x")
        with Livro(arquivo) as livro:
            eventos = livro.historico("x")
            self.assertEqual([e["evento"] for e in eventos], ["confirmacao", "edicao", "reversao"])
            for e, par in zip(eventos, [(10000, 10100), (10100, 10100), (10100, 10000)]):
                self.assertEqual(e["envio"], envio)
                self.assertIsNotNone(datetime.fromisoformat(e["instante"]).tzinfo)
                self.assertEqual(tuple(json.loads(e[k])["dados"]["centavos"]
                                       for k in ("antes", "depois")), par)
            self.assertEqual(livro.confirmar("x", oficial, livro.novo_envio()).dados, oficial)

    def test_confirmacoes_simultaneas(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        def confirmar(valor):
            with Livro(arquivo) as conexao:
                oficial = Dados(Natureza.DESPESA, valor, dia, "2026-07")
                barreira.wait()
                try:
                    return conexao.confirmar("a", oficial, envio).dados.centavos
                except ValueError as erro:
                    self.assertIn("vínculo", str(erro))
                    return None

        dia = date(2026, 6, 25)
        for segundo in (10100, 10200):
            with self.subTest(segundo=segundo), TemporaryDirectory() as pasta:
                arquivo = Path(pasta) / "teste.db"
                barreira = Barrier(2, timeout=5)
                with Livro(arquivo) as livro, ThreadPoolExecutor(2) as executor:
                    livro.incluir(Natureza.DESPESA, "a", 10000, dia, "Pix", datetime(2026, 6, 26))
                    envio = livro.novo_envio()
                    resultados = list(executor.map(confirmar, [10100, segundo]))
                    self.assertEqual(resultados.count(None), int(segundo != 10100))
                    valor = livro.obter("a").dados.centavos
                    self.assertEqual(set(resultados) - {None}, {valor})
                    self.assertEqual(livro.resumo("2026-07"), (valor, 1))
                    self.assertEqual(len(livro.historico("a")), 1)
                    livro.desfazer("a")
                    self.assertEqual(livro.resumo("2026-06"), (10000, 1))
