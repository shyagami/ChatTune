import json
from unittest import TestCase
from unittest.mock import patch

from arquivos import ArquivoIncompativel, documento
from layout_local import LayoutInseguro, sugerir_layout

CSV = b"Quantia;Memo;Dia;Saldo\n-12,30;Loja Privada;01/06/2026;400,00\n"
MAPA = dict(data=2, descricao=1, valor=0)


class LLM(TestCase):
    def setUp(self):
        self.conexao = self.enterContext(patch("llm_local.HTTPConnection"))
        self.http = self.conexao.return_value
        self.resposta = self.http.getresponse.return_value
        self.resposta.status = 200

    def responder(self, content):
        self.resposta.read.return_value = json.dumps({
            "done":True, "message":{"content":content}
        }).encode()

    def test_so_cabecalhos_locais(self):
        self.responder('{"data":"dia","descricao":"memo","valor":"quantia"}')
        mapa = sugerir_layout(CSV)
        self.assertEqual(mapa, MAPA)
        self.conexao.assert_called_once_with("127.0.0.1",11434,timeout=60)
        requisicao = self.http.request.call_args.args[2].decode()
        for valor in ("Loja Privada", "12,30", "01/06/2026", "saldo", "400,00"):
            self.assertNotIn(valor,requisicao)
        doc = documento(CSV, "extrato", "teste", mapa=mapa)
        self.assertEqual(doc["movimentos"][0]["valorCentavos"], -1230)
        self.assertEqual(doc["movimentos"][0]["extracao"], "llm_local")

    def test_recusar_mapa_invalido(self):
        for mapa in (dict(MAPA,valor=3), dict(MAPA,valor=False), dict(MAPA,data=0),
                     dict(MAPA,valor=-1),dict(MAPA,confirmar=True)):
            with self.assertRaises(ArquivoIncompativel):
                documento(CSV,"extrato","teste",mapa=mapa)
        self.http.request.assert_not_called()

    def test_respostas_invalidas(self):
        for conteudo in ('{}','{"data":"dia","descricao":"memo","valor":"saldo"}',
                         '{"data":"dia","valor":"quantia","descricao":null}',
                         '{"data":"dia","descricao":"memo","valor":"quantia","valor":"saldo"}'):
            self.responder(conteudo)
            with self.assertRaises(LayoutInseguro):
                sugerir_layout(CSV)
        self.http.request.side_effect = TimeoutError
        with self.assertRaises(LayoutInseguro):
            sugerir_layout(CSV)

    def test_sem_ignorar_linhas(self):
        with self.assertRaises(ArquivoIncompativel):
            documento(CSV + b"texto sem colunas\n","extrato","teste",mapa=MAPA)
