from datetime import date, datetime
from io import BytesIO
from unittest import TestCase

from arquivos import importar
from competencia import Dados, Livro, Natureza
from pagamentos import operar as pagamento
from relatorio import mensal
from revisao import Lote
from transferencias import operar as transferencia


class RelatorioMensal(TestCase):
    def setUp(self):
        self.livro = self.enterContext(Livro())
        self.agora = datetime.now()

    def importar(self, conta, linhas, tipo="extrato", mes="2026-06"):
        raw = ("data,descricao,valor\n" + linhas).encode()
        formato, registros = importar(raw, tipo, conta, mes)
        lote = Lote(self.livro, BytesIO(raw), formato, registros)
        self.addCleanup(lote._descartar)
        return lote

    def totais(self, mes, entradas, gastos):
        card = mensal(self.livro, mes)
        self.assertEqual(card["nome"], "MonthlyReportCard")
        props = card["props"]
        self.assertEqual(props["competencia"], mes)
        self.assertEqual(props["receitasCentavos"], sum(entradas))
        self.assertEqual(props["despesasCentavos"], sum(gastos))
        return props

    def test_tarifa_pagamento_e_reversao(self):
        self.importar("Banco", "2026-06-01,Salario,2000.00\n2026-06-02,Padaria,-12.34\n"
                      "2026-06-03,Pix enviado,-500.00").confirmar([], self.agora, decisoes={"3":1})
        self.importar("Reserva", "2026-07-01,Pix recebido,495.00").confirmar(
            [], self.agora, decisoes={"1":1})
        pagamento(self.livro, dict(acao="registrar", referencia="c"*32, origem="Banco",
                                   cartao="Azul", centavos=40000, dia="2026-06-10"))
        def agir(acao, **kwargs):
            s, = transferencia(self.livro, {})
            transferencia(self.livro, dict(acao=acao, saida=s["id"], versao=s["versao"], **kwargs))
        agir("destino", apelido="Reserva")
        self.totais("2026-06", [200000], [1234])
        s, = transferencia(self.livro, {})
        agir("vincular", entrada=s["candidatas"][0]["id"], diferenca=500, tarifa="gerar")
        self.totais("2026-06", [200000], [1234, 500])
        self.totais("2026-07", [], [])
        agir("desvincular")
        self.totais("2026-06", [200000], [1234])
        self.totais("2026-07", [], [])

    def test_mudanca_de_ciclo(self):
        dados = Dados(Natureza.DESPESA, 10000, date(2026,6,29), "2026-06")
        chave, = self.livro.gravar_compra("Loja", dados, 1, self.agora)
        linha = "2026-06-29,Loja,101.00"
        lote = self.importar("Azul", linha, "fatura", "2026-07")
        antigo = self.importar("Azul", linha, "fatura", "2026-07")
        self.totais("2026-06", [], [10000])
        self.totais("2026-07", [], [])
        with self.assertRaises(ValueError):
            lote.previa_mensal(self.livro, 1, 0)
        card = lote.previa_mensal(self.livro, 1, 1)["props"]
        self.assertEqual(card["despesasCentavos"], 10000)
        self.assertEqual(card["provisorias"][0]["valorCentavos"], 10000)
        divergencia, = card["divergencias"]
        self.assertEqual(divergencia["valorRegistradoCentavos"], 10000)
        self.assertEqual(divergencia["valorCobradoCentavos"], 10100)
        self.assertEqual(divergencia["competenciaCobrada"], "2026-07")
        lote.confirmar([], self.agora, escolhas={f"parcela_{lote.envio}_1":["1"]})
        with self.assertRaises(ValueError):
            antigo.previa_mensal(self.livro, 1, 1)
        self.assertEqual(self.importar("Azul", linha, "fatura", "2026-07").quantidade_confirmadas, 1)
        self.totais("2026-06", [], [])
        self.assertEqual(self.totais("2026-07", [], [10100])["provisorias"], [])
        self.livro.desfazer(chave)
        self.totais("2026-06", [], [10000])
        self.totais("2026-07", [], [])

    def test_mes_invalido_e_revisao_expirada(self):
        with self.assertRaises(ValueError):
            mensal(self.livro, "2026-13")
        self.livro.gravar_compra("Loja", Dados(Natureza.DESPESA, 10000, date(2026,6,1),
                                              "2026-06"), 1, self.agora)
        lote = self.importar("Azul", "2026-06-01,Loja,100.00", "fatura")
        self.assertEqual(lote.previa_mensal(self.livro, 1, 1)["props"]["divergencias"], [])
        lote._descartar()
        with self.assertRaises(TimeoutError):
            lote.previa_mensal(self.livro, 1, 1)

    def test_ciclo_adjacente_exige_nome_e_escolha_explicita(self):
        dados = Dados(Natureza.DESPESA, 20000, date(2026, 12, 30), "2026-12")
        self.livro.gravar_compra("Loja", dados, 2, self.agora)
        outra = self.importar("Azul", "2026-12-30,Outra,101.00", "fatura", "2027-01")
        self.assertEqual(len(outra.opcoes[1][1]), 1)
        lote = self.importar("Azul", "2026-12-30,Loja,101.00", "fatura", "2027-01")
        self.assertEqual(lote.previa_mensal(self.livro, 1, 1)["props"]["competencia"], "2027-01")
        self.assertEqual(lote.previa_mensal(self.livro, 1, 2)["props"]["competencia"], "2026-12")
        lote.confirmar([], self.agora, escolhas={f"parcela_{lote.envio}_1":["2"]})
        self.totais("2026-12", [], [])
        self.totais("2027-01", [], [10000, 10100])
