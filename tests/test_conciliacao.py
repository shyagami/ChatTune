from datetime import datetime, timezone
from io import BytesIO
from unittest import TestCase

from arquivos import importar
from competencia import Livro, Natureza
from revisao import Lote


class Central(TestCase):
    def setUp(self):
        self.livro = self.enterContext(Livro())
        self.agora = datetime.now(timezone.utc)

    def lote(self, linhas, tipo="extrato"):
        raw = ("data,descricao,valor\n" + linhas).encode()
        formato, itens = importar(raw, tipo, "Teste", "2001-01")
        lote = Lote(self.livro, BytesIO(raw), formato, itens)
        self.addCleanup(lote._descartar)
        return lote

    def test_liquidacao_dois_documentos(self):
        fatura = self.lote("2001-01-02,Padaria,10.00\n2001-01-03,Pagamento recebido,-10.00", "fatura")
        self.assertEqual(fatura.pendentes, {"2"})
        fatura.confirmar([], self.agora, decisoes={"2":0}, categorias={"1":"Lanche"})
        mov = "2001-01-04,Pagamento de fatura,-10.00"
        banco = self.lote(mov)
        self.assertTrue(banco.revisoes["1"].rotulos()[0].startswith("Vincular"))
        banco.confirmar([], self.agora, decisoes={"1":0})
        self.assertEqual(self.lote(mov).quantidade_confirmadas, 1)
        self.assertEqual(self.livro.resumo("2001-01"), (1000, 1))
        self.assertEqual(self.livro.relatorio("2001-01").receitas, 0)
        self.assertEqual(self.livro.db.execute("SELECT count(*) FROM lancamentos").fetchone()[0], 2)
        self.assertEqual(self.livro.db.execute("SELECT categoria FROM lancamentos WHERE natureza='despesa'").fetchone()[0], "Lanche")

    def test_entrada_bancaria_nao_liquida_fatura(self):
        lote = self.lote("2001-01-02,Pagamento recebido,10.00")
        self.assertNotIn(Natureza.PAGAMENTO, lote.revisoes["1"].opcoes)
        self.assertIn("Entrada de", lote.resumos[0])

    def test_mantem_compra_separada(self):
        self.lote("2001-01-01,Padaria,-10.00").confirmar([], self.agora)
        lote = self.lote("2001-01-03,Padaria,-10.00")
        self.assertEqual(len(lote.revisoes["1"].opcoes), 2)
        lote.confirmar([], self.agora, decisoes={"1":1})
        self.assertEqual(self.livro.resumo("2001-01"), (2000, 2))

    def test_sem_vinculo_por_valor_divergente(self):
        self.lote("2001-01-01,Padaria,-10.00").confirmar([], self.agora)
        lote = self.lote("2001-01-02,Padaria,-11.00")
        self.assertEqual(list(lote.revisoes["1"].opcoes), [Natureza.DESPESA])

    def test_tipos_de_entrada(self):
        raw = "2001-01-01,Deposito,10.00\n2001-01-02,Deposito,20.00\n2001-01-03,Deposito,30.00"
        lote = self.lote(raw)
        self.assertEqual(lote.entradas["1"], (Natureza.RECEITA, Natureza.TRANSFERENCIA, Natureza.EMPRESTIMO))
        lote.confirmar([], self.agora, decisoes={"2":1, "3":2})
        self.assertEqual(self.livro.relatorio("2001-01").receitas, 1000)
        self.assertEqual(self.livro.resumo("2001-01"), (0, 0))
        self.assertEqual(self.lote(raw).quantidade_confirmadas, 3)
        self.assertEqual(self.livro.db.execute(
            "SELECT natureza FROM lancamentos WHERE centavos=3000").fetchone()[0], "emprestimo")

    def test_emprestimo_explicito(self):
        lote = self.lote("2001-01-01,Crédito empréstimo,10.00")
        self.assertIn("Empréstimo", lote.revisoes["1"].rotulos())
        lote.confirmar([], self.agora, decisoes={"1":2})
        self.assertEqual(self.livro.relatorio("2001-01").receitas, 0)

    def test_concorrencia_e_atomicidade(self):
        linha = "2001-01-01,Pagamento de fatura,-10.00"
        lote = self.lote(linha+"\n2001-01-02,Padaria,-9.00")
        for decisoes in ({}, {"1":True}, {"1":-1}, {"1":55}, {"2":0}):
            with self.assertRaises(ValueError):
                lote.confirmar([], self.agora, decisoes=decisoes)
        self.lote(linha).confirmar([], self.agora, decisoes={"1":0})
        with self.assertRaises(ValueError):
            lote.confirmar([], self.agora, decisoes={"1":0})
        self.assertEqual(self.livro.resumo("2001-01"), (0, 0))
