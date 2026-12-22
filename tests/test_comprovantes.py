from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from competencia import Livro
from comprovantes import comprovante, interpretar_pix
from revisao import Lote

PIX = """Comprovante de transferência
01 JAN 2001 - 01:00:00
Valor R$ 1,00
Tipo de transferência Pix
Destino
Nome Pessoa Exemplo
CPF fictício
Chave sigilosa"""


class Comprovantes(TestCase):
    def test_sem_dados_pessoais_e_sem_duplicar(self):
        with patch("comprovantes.extrair", return_value=[(PIX, True)]):
            formato, linhas = comprovante(b"imagem", "pagamento", "Principal")
        self.assertEqual(linhas[0].campos["valor"], "-1.00")
        with TemporaryDirectory() as pasta, Livro(Path(pasta)/"teste.db") as livro:
            lote = Lote(livro, BytesIO(), formato, linhas)
            for dado in ("Pessoa Exemplo", "CPF", "sigilosa"):
                self.assertNotIn(dado, repr((linhas, lote.resumos, lote.detalhes)))
            agora = datetime.now(timezone.utc)
            with self.assertRaises(ValueError):
                lote.confirmar([], agora)
            lote.confirmar([], agora, conferiu_colunas=True)
            repetido = Lote(livro, BytesIO(), formato, linhas)
            self.assertEqual(repetido.quantidade_confirmadas, 1)
            self.assertFalse(repetido.aceitas)
            repetido.confirmar([], agora, conferiu_colunas=True)

    def test_recebimento(self):
        self.assertEqual(interpretar_pix(PIX, "recebimento")[2], "receita")

    def test_contas_proprias(self):
        texto = "Comprovante do Pix\n01/01/2001\nValor pago\nR$ 1,00\nPara\nPessoa A\nDe\nPessoa A"
        self.assertEqual(interpretar_pix(texto, "pagamento")[2], "transferencia")

    def test_ambiguidades(self):
        for extra in ("\nValor R$ 2,00", "\n02/01/2001", "\nAgendado", "\nCancelado"):
            with self.assertRaises(ValueError):
                interpretar_pix(PIX+extra, "pagamento")
