from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from competencia import Dados, Livro, Natureza, Relatorio

DIA = date(2026, 6, 15)
CRIADO = datetime(2026, 6, 16)
MES = "2026-06"
LOTE = [("a", Dados(Natureza.RECEITA, 20000, DIA, MES)),
        ("b", Dados(Natureza.DESPESA, 10000, DIA, MES))]


class TestLote(unittest.TestCase):
    def test_conflito_reverte_linha_anterior(self):
        with Livro() as livro:
            livro.gravar_aceitos([("b", Dados(Natureza.RECEITA, 10000, DIA, MES))], CRIADO)
            with self.assertRaises(ValueError):
                livro.gravar_aceitos(LOTE, CRIADO)
            self.assertEqual(livro.relatorio(MES), Relatorio(10000, 0))
            with self.assertRaises(KeyError):
                livro.obter("a")

    def test_duplo_clique(self):
        arquivo = Path(self.enterContext(TemporaryDirectory())) / "lote.sqlite"
        barreira = Barrier(2, timeout=5)

        def confirmar():
            with Livro(arquivo) as livro:
                barreira.wait()
                livro.gravar_aceitos(LOTE, CRIADO)

        with Livro(arquivo) as livro, ThreadPoolExecutor(max_workers=2) as executor:
            tarefas = [executor.submit(confirmar) for _ in range(2)]
            for tarefa in tarefas:
                tarefa.result()
            self.assertEqual(livro.relatorio(MES), Relatorio(20000, 10000))
