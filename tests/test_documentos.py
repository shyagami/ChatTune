from datetime import date
import unittest
from unittest.mock import Mock, patch

from documentos import Proposta, processar
from importacao import Revisao, preparar_documento


class Documentos(unittest.TestCase):
    def test_minimizacao(self):
        enviar = Mock(return_value="Alimentação")
        with patch("documentos.extrair", return_value=[
                ("15/06/2026 Padaria Sol R$ 45,90", True),
                ("15/06/2026 Loja Azul R$ 10,00", True),
                ("15/06/2026 Padaria Sol Ana Exemplo R$ 45,90", True)]):
            itens = preparar_documento("PDF", b"original", comerciais=("Padaria Sol",),
                                       categorias={"Loja Azul": "Casa"}, transporte=enviar)
        enviar.assert_called_once_with(b'{"descricao":"Padaria Sol"}')
        self.assertEqual(itens[0], Proposta(date(2026, 6, 15), 4590, "Padaria Sol", "Alimentação"))
        self.assertEqual(itens[1].categoria, "Casa")
        self.assertEqual(itens[2], Revisao("Higienização incerta"))

    def test_bloqueios(self):
        enviar = Mock()
        for linha in ("Padaria Sol R$ 45,90", "15/06/2026 Padaria Sol",
                      "31/02/2026 Padaria Sol R$ 45,90", "15/06/2026 Padaria Sol R$ 4?,90",
                      "15/06/2026 Padaria Sol CPF 123 R$ 45,90",
                      "15/06/2026 Estorno Padaria Sol R$ 45,90",
                      "15/06/2026 Ana Exemplo R$ 45,90"):
            with self.subTest(linha=linha):
                self.assertIsInstance(processar(linha, True, ("Padaria Sol",), {}, enviar), Revisao)
        self.assertIsInstance(processar("15/06/2026 Padaria Sol R$ 45,90", False,
                                       ("Padaria Sol",), {}, enviar), Revisao)
        enviar.assert_not_called()

    def test_sse_antes_da_extracao(self):
        from io import BytesIO
        from catalogo import Medicao
        from importacao import revisar_documento_sse
        saida = BytesIO()
        m = Medicao()

        def extrair(*args):
            self.assertIn(b"event: processing_status", saida.getvalue())
            self.assertIsNotNone(m.primeiro_ms)
            self.assertIsNone(m.completa_ms)
            return [("15/06/2026 Padaria Sol R$ 45,90", True), ("?", False)]

        with patch("documentos.extrair", side_effect=extrair):
            revisar_documento_sse(saida, m, "PDF", b"original", comerciais=("Padaria Sol",),
                                  transporte=lambda corpo: "Alimentos")
        self.assertEqual(saida.getvalue().count(b"event: linha"), 2)
        self.assertLess(saida.getvalue().index(b"Alimentos"), saida.getvalue().index(b"incerta"))
        self.assertIsNotNone(m.completa_ms)
