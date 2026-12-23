from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase

from arquivos import importar
from competencia import Livro, Natureza
from dividas import operar
from revisao import Lote


class Dividas(TestCase):
    def setUp(self):
        self.arquivo = Path(self.enterContext(TemporaryDirectory())) / "livro.db"
        self.livro = self.enterContext(Livro(self.arquivo))
        self.agora = datetime(2001, 1, 2)
        self.importar()
        self.entrada, = self.consultar()["livres"]
        self.criar = dict(acao="criar", nome="Crédito A", principal=100000,
                          condicoes="10 parcelas, juros fixos, vencimento dia 15",
                          confirmado=True, chave=self.entrada["chave"],
                          recebido=95000, dia="2001-01-01")

    def importar(self):
        raw = b"data,descricao,valor\n2001-01-01,Credito emprestimo,950.00"
        formato, linhas = importar(raw, "extrato", "Teste")
        lote = Lote(self.livro, BytesIO(raw), formato, linhas)
        self.addCleanup(lote._descartar)
        lote.confirmar([], self.agora, decisoes={} if lote.quantidade_confirmadas else {"1":2})
        return lote.quantidade_confirmadas

    def consultar(self):
        return operar(self.livro, {})

    def criar_contrato(self):
        return operar(self.livro, self.criar)["contratos"][0]

    def pagar(self, **mudancas):
        pedido = dict(acao="pagar", contrato=1, referencia="a"*32, versao=0, dia="2001-02-15",
                      total=23500, amortizacao=20000, juros=3000, encargos=500)
        return operar(self.livro, dict(pedido, **mudancas))["contratos"][0]

    def test_legado_e_reenvio(self):
        self.assertTrue(self.entrada["origem"])
        # Reabrir o livro com o esquema anterior ao módulo de dívidas.
        self.livro.db.executescript("""
            DROP TABLE pagamentos_divida;
            DROP TABLE entradas_divida;
            DROP TABLE dividas;
        """)
        with Livro(self.arquivo) as novo:
            self.assertEqual(operar(novo, {}), dict(livres=[self.entrada], contratos=[]))
            c, = operar(novo, self.criar)["contratos"]
            self.assertEqual(c["saldo"], 100000)
        self.assertEqual(self.importar(), 1)
        self.assertEqual(self.consultar(), dict(livres=[], contratos=[c]))
        self.assertEqual(c["entradas"], [self.entrada])
        self.assertEqual(self.livro.relatorio("2001-01").receitas, 0)

    def test_confirmacao_obrigatoria(self):
        for campos in (dict(confirmado=False), dict(confirmado=1), dict(condicoes=" "),
                       dict(principal=0), dict(principal=True), dict(recebido=100000),
                       dict(chave="outra"), dict(dia="2001-01-02")):
            with self.subTest(**campos), self.assertRaises(ValueError):
                operar(self.livro, dict(self.criar, **campos))
        self.assertEqual(self.consultar()["contratos"], [])

    def test_duas_liberacoes(self):
        self.criar_contrato()
        self.livro.incluir(Natureza.EMPRESTIMO, "segunda", 5000, date(2001,1,2), "Pix", self.agora)
        segunda = dict(self.criar, chave="segunda", recebido=5000, dia="2001-01-02", nome="credito a")
        with self.assertRaises(ValueError):
            operar(self.livro, segunda)
        c, = operar(self.livro, dict(segunda, acao="vincular", contrato=1))["contratos"]
        self.assertEqual([r["centavos"] for r in c["entradas"]], [95000,5000])
        self.assertEqual(c["saldo"], 100000)
        self.assertEqual(self.livro.relatorio("2001-01").receitas, 0)

    def test_parcial_total_e_historico(self):
        self.criar_contrato()
        parcial = self.pagar()
        self.assertEqual(parcial["saldo"], 80000)
        self.assertEqual(self.pagar(), parcial)
        with self.assertRaises(ValueError):
            self.pagar(referencia="b"*32)
        final = self.pagar(referencia="b"*32, versao=1, dia="2001-03-15", total=81000,
                            amortizacao=80000, juros=1000, encargos=0)
        self.assertEqual(final["saldo"], 0)
        self.assertEqual([p["saldo"] for p in final["pagamentos"]], [80000,0])
        with Livro(self.arquivo) as novo:
            self.assertEqual(operar(novo, {})["contratos"], [final])
        self.assertEqual(self.livro.resumo("2001-02"), (0,0))

    def test_pagamentos_invalidos(self):
        c = self.criar_contrato()
        for campos in (dict(total=23501), dict(juros=-1), dict(contrato=55),
                       dict(dia="2000-12-31"), dict(dia="9999-01-01"),
                       dict(amortizacao=100001,total=103501)):
            with self.subTest(**campos), self.assertRaises(ValueError):
                self.pagar(**campos)
        self.assertEqual(self.consultar()["contratos"], [c])
        self.pagar()
        with self.assertRaises(ValueError):
            self.pagar(dia="2001-02-16")

    def test_vinculo_concorrente(self):
        inicio = Barrier(2, timeout=5)
        def criar(nome):
            with Livro(self.arquivo) as livro:
                inicio.wait()
                try:
                    operar(livro, dict(self.criar, nome=nome))
                    return True
                except ValueError:
                    return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(criar, ["A","B"])), 1)
        self.assertEqual(len(self.consultar()["contratos"]), 1)
