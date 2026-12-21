import json
from datetime import datetime
from io import BytesIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from arquivos import ArquivoIncompativel, documento, importar
from competencia import Livro
from interpretador import SCHEMA, VALIDADOR, interpretar_json
from revisao import Lote

NOVO = ("Valor total em reais;Saldo disponível;Nome do estabelecimento comercial;Data da transação (local)\n"
        "12,03;999,00;Loja Fictícia;01/12/2026\n").encode()
CSV = b"date,title,amount\n2026-12-01,Loja,12.03\n2026-12-02,Pagamento da fatura,-30.00\n"


class TestInterpretador(TestCase):
    def test_exemplo_e_contrato(self):
        VALIDADOR.check_schema(SCHEMA)
        exemplo = Path(__file__).resolve().parents[1]/"documento.exemplo.json"
        VALIDADOR.validate(json.loads(exemplo.read_text()))
        doc = documento(CSV,"fatura","Cartão privado","2027-01")
        self.assertNotIn("Cartão privado",json.dumps(doc, ensure_ascii=False))
        compra, pagamento = doc["movimentos"]
        self.assertEqual(compra["competencia"],"2027-01")
        self.assertEqual(compra["valorCentavos"],-1203)
        self.assertIsNone(compra["naturezaSugerida"])
        self.assertEqual(pagamento["valorCentavos"],3000)
        self.assertEqual(pagamento["naturezaSugerida"],"pagamento_fatura")
        self.assertIsNone(doc["resumoFatura"])

    def test_colunas_fora_do_catalogo(self):
        formato, linhas = importar(NOVO,"extrato","Conta")
        self.assertEqual(linhas[0].campos["valor"],"12.03")
        self.assertEqual(linhas[0].campos["descricao"],"Loja Fictícia")
        with Livro() as livro:
            lote = Lote(livro,BytesIO(NOVO),formato,linhas)
            self.addCleanup(lote._descartar)
            self.assertTrue(lote.colunas_sugeridas)
            with self.assertRaises(ValueError):
                lote.confirmar([],datetime.now())
            self.assertEqual(livro.relatorio("2026-12").receitas,0)
            lote.confirmar([],datetime.now(),conferiu_colunas=True)
            self.assertEqual(livro.relatorio("2026-12").receitas,1203)

    def test_coluna_ambigua_bloqueada(self):
        with self.assertRaises(ArquivoIncompativel):
            documento(NOVO.replace("Saldo disponível".encode(),b"Valor da transacao"),"extrato","Conta")

    def test_rejeita_manipulacao_antes_da_previa(self):
        for campo, valor in (("valorCentavos",-1204), ("valorCentavos",-1203.0),
                            ("data","2026-11-30"), ("descricao","Outro"),
                            ("naturezaSugerida","confirmada"),("confirmar",True)):
            def alterar(evidencia):
                doc = json.loads(interpretar_json(evidencia))
                doc["movimentos"][0][campo] = valor
                return json.dumps(doc)
            with self.subTest(campo=campo), patch("arquivos.interpretar_json",alterar):
                with self.assertRaises(ArquivoIncompativel):
                    importar(CSV,"fatura","Cartão","2026-12")

    def test_nao_permite_omissao_ou_reordenacao(self):
        for acao in (list.pop,list.reverse):
            def alterar(evidencia):
                doc = json.loads(interpretar_json(evidencia))
                acao(doc["movimentos"])
                return json.dumps(doc)
            with patch("arquivos.interpretar_json",alterar), self.assertRaises(ArquivoIncompativel):
                importar(CSV,"extrato","Conta")

    def test_sugestao_divergente_exige_revisao(self):
        formato, linhas = importar(CSV,"extrato","Conta")
        with Livro() as livro:
            lote = Lote(livro,BytesIO(CSV),formato,linhas)
            self.addCleanup(lote._descartar)
            self.assertIn("2",lote.pendentes)
            self.assertEqual(livro.resumo("2026-12"),(0,0))
