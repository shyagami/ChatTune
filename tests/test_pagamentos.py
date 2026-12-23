from datetime import datetime
from io import BytesIO
from unittest import TestCase

from arquivos import importar
from competencia import Livro
from pagamentos import operar
from revisao import Lote


class Pagamentos(TestCase):
    def setUp(self):
        self.livro = self.enterContext(Livro())
        self.pedido = dict(acao="registrar", referencia="a"*32, dia="2001-01-31",
                           origem="Banco", cartao="Azul", centavos=40000)

    def registrar(self, **mudancas):
        return operar(self.livro, dict(self.pedido, **mudancas))

    def lote(self, cartao=False, apelido=None, duas=False, valor="400.00"):
        tipo, conta, nome = (("fatura", "Azul", "Pagamento recebido") if cartao
                             else ("extrato", "Banco", "Pagamento de fatura"))
        linhas = f"2001-02-01,{nome},-{valor}\n"
        raw = ("data,descricao,valor\n" + linhas * (2 if duas else 1)).encode()
        formato, itens = importar(raw, tipo, apelido or conta, "2001-02")
        lote = Lote(self.livro, BytesIO(raw), formato, itens)
        self.addCleanup(lote._descartar)
        return lote

    def associar(self, p, **mudancas):
        pedido = dict(acao="fatura", chave=p["chave"], anterior=p["fatura"],
                      origem="Banco", cartao="Azul", mes="2001-01")
        return operar(self.livro, {**pedido, **mudancas})

    def test_antes_da_fatura(self):
        for erro in (dict(origem=" "), dict(cartao=""), dict(centavos=0), dict(centavos=True)):
            with self.assertRaises(ValueError):
                self.registrar(**erro)
        p, = self.registrar()
        self.assertIsNone(p["fatura"])
        self.assertFalse(p["saida"] or p["credito"])
        self.assertEqual(self.registrar(), [p])
        with self.assertRaises(ValueError):
            self.registrar(centavos=500)
        for erro in (dict(cartao="Outro"), dict(origem="Outra"), dict(mes="2001-13")):
            with self.assertRaises(ValueError):
                self.associar(p, **erro)
        self.assertEqual(self.associar(p)[0]["fatura"], "2001-01")
        with self.assertRaises(ValueError):
            self.associar(p, mes="2001-02")

    def test_dois_pagamentos_mesma_fatura(self):
        self.registrar()
        for p in self.registrar(referencia="b"*32):
            self.associar(p)
        for cartao in (True, False):
            lote = self.lote(cartao, duas=True)
            for pendencia in lote.revisoes.values():
                self.assertIn("#1", pendencia.rotulos()[0])
                self.assertIn("#2", pendencia.rotulos()[1])
            with self.assertRaises(ValueError):
                lote.confirmar([], datetime.now(), decisoes={"1":0,"2":0})
            self.assertFalse(any(p["credito" if cartao else "saida"] for p in operar(self.livro, {})))
            lote.confirmar([], datetime.now(), decisoes={"1":0,"2":1})
            self.assertEqual(self.lote(cartao, duas=True).quantidade_confirmadas, 2)
        itens = operar(self.livro, {})
        self.assertEqual(len(itens), 2)
        for p in itens:
            self.assertTrue(p["saida"] and p["credito"])
            self.assertEqual(p["fatura"], "2001-01")
        for mes in ("2001-01", "2001-02"):
            self.assertEqual(self.livro.resumo(mes), (0,0))
            self.assertEqual(self.livro.relatorio(mes).receitas, 0)
        db = self.livro.db
        self.assertEqual(db.execute("SELECT count(*) FROM lancamentos").fetchone()[0], 2)
        self.assertEqual(db.execute("SELECT count(*) FROM conciliacoes").fetchone()[0], 4)
        self.assertEqual(db.execute("SELECT count(*) FROM auditoria_pagamentos").fetchone()[0], 8)

    def test_lados_e_concorrencia(self):
        p, = self.registrar()
        for lote in (self.lote(apelido="Outro"), self.lote(True, "Outro"), self.lote(valor="401.00")):
            self.assertNotIn(p["chave"], lote.revisoes["1"].opcoes)
        antigo = self.lote()
        self.lote().confirmar([], datetime.now(), decisoes={"1":0})
        with self.assertRaises(ValueError):
            antigo.confirmar([], datetime.now(), decisoes={"1":0})
        self.lote(True).confirmar([], datetime.now(), decisoes={"1":0})
        atual, = operar(self.livro, {})
        self.assertTrue(atual["saida"] and atual["credito"])
        self.assertIsNone(atual["fatura"])

    def test_importacao_antes_do_cadastro(self):
        self.lote().confirmar([], datetime.now(), decisoes={"1":0})
        p, = operar(self.livro, {})
        self.associar(p)
        self.lote(True).confirmar([], datetime.now(), decisoes={"1":0})
        final, = operar(self.livro, {})
        self.assertEqual(final["chave"], p["chave"])
        self.assertTrue(final["credito"] and final["saida"])

    def test_janela_inclusiva_e_despesa_existente(self):
        antes, = self.registrar(dia="2001-01-28")
        itens = self.registrar(referencia="b"*32, dia="2001-01-29")
        dentro = next(p for p in itens if p["chave"] != antes["chave"])
        raw = b"data,descricao,valor\n2001-02-01,Loja,123.45\n2001-02-01,Pagamento recebido,-400.00"
        formato, linhas = importar(raw, "fatura", "Azul", "2001-02")
        lote = Lote(self.livro, BytesIO(raw), formato, linhas)
        self.addCleanup(lote._descartar)
        opcoes = lote.revisoes["2"].opcoes
        self.assertNotIn(antes["chave"], opcoes)
        self.assertIn(dentro["chave"], opcoes)
        lote.confirmar([], datetime.now(), decisoes={"2":0})
        self.lote().confirmar([], datetime.now(), decisoes={"1":0})
        self.assertEqual(self.livro.resumo("2001-02"), (12345, 1))
        self.assertEqual(self.livro.relatorio("2001-02").receitas, 0)

    def test_saida_generica_exige_escolha(self):
        p, = self.registrar()
        raw = b"data,descricao,valor\n2001-02-01,Debito automatico,-400.00"
        formato, linhas = importar(raw, "extrato", "Banco")
        lote = Lote(self.livro, BytesIO(raw), formato, linhas)
        self.addCleanup(lote._descartar)
        self.assertIn(p["chave"], lote.revisoes["1"].opcoes)
        with self.assertRaises(ValueError):
            lote.confirmar([], datetime.now())
        lote.confirmar([], datetime.now(), decisoes={"1":0})
        self.assertEqual(self.livro.resumo("2001-02"), (0, 0))
