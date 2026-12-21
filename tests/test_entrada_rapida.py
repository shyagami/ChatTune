from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from avulsa import RevisaoAvulsa, faltantes, ler_texto_pix
from competencia import Livro


class TestEntradaRapida(unittest.TestCase):
    def test_evidencias(self):
        texto = "Café Sol | R$ 1.250,03 | 29/02/2024 | PIX"
        dados = ler_texto_pix(texto)
        self.assertEqual(dados, dict(descricao="Café Sol", valorCentavos=125003,
                                     data="2024-02-29", contaOuCartaoId="pix-local"))
        for trecho, troca in [("Café Sol", ""), ("PIX", "talvez Pix"), ("2024", "2025"),
                              ("1.250,03", "1.25,03"), ("1.250,03", "20,00 + 5,00"),
                              ("PIX", "PIX | cartão")]:
            with self.subTest(troca=troca):
                self.assertTrue(faltantes(ler_texto_pix(texto.replace(trecho, troca))))

    def setUp(self):
        pasta = self.enterContext(TemporaryDirectory())
        self.banco = Path(pasta)/"rapida.db"
        self.agora = datetime(2026, 6, 1)
        self.dados = ler_texto_pix("Loja | 35,00 | 20/06/2026 | Pix")
        with Livro(self.banco) as livro:
            r = RevisaoAvulsa.consultar(livro, dict(self.dados, data="2026-06-01"))
            r.confirmar(livro, "nova", self.agora, regra="automatizar",
                        correcoes={"categoriaId":"Outros"})
            entrada = RevisaoAvulsa.consultar(livro, self.dados, interacao="teste")
            self.chave = entrada.confirmar(livro, "nova", self.agora, referencia="recibo")

    def test_apos_reabrir(self):
        with Livro(self.banco) as livro:
            self.assertEqual(livro.resumo("2026-06"), (7000, 2))
            with self.assertRaises(ValueError):
                livro.desfazer_entrada("teste", "invalido")
            livro.desfazer_entrada("teste", "recibo")
        with Livro(self.banco) as livro:
            livro.desfazer_entrada("teste", "recibo")
            self.assertEqual(livro.resumo("2026-06"), (3500, 1))
            with self.assertRaises(KeyError):
                livro.obter(self.chave)
            entrada = RevisaoAvulsa.consultar(livro, self.dados, interacao="teste")
            self.assertFalse(entrada.previa()["props"]["possiveisDuplicados"])
            with self.assertRaises(ValueError):
                entrada.confirmar(livro, "nova", self.agora, referencia="outro")
            self.assertEqual(livro.resumo("2026-06"), (3500, 1))

    def test_edicao_impede_reversao_antiga(self):
        with Livro(self.banco) as livro:
            livro.editar(self.chave, categoria="Saúde")
            with self.assertRaises(ValueError):
                livro.desfazer_entrada("teste", "recibo")
            self.assertEqual(livro.obter(self.chave).categoria, "Saúde")
            self.assertEqual(livro.resumo("2026-06"), (7000, 2))
