import unittest
from dataclasses import replace
from datetime import date, datetime

from competencia import Dados, Livro, Natureza
from parcelas import distribuir, parcelar


class TestParcelas(unittest.TestCase):
    def test_residuo_e_virada(self):
        compra = Dados(Natureza.DESPESA, 10000, date(2026, 11, 27), "2026-12")
        itens = parcelar(compra, 3)
        self.assertEqual([i.centavos for i in itens], [3334, 3333, 3333])
        self.assertEqual([i.billing_month for i in itens], ["2026-12", "2027-01", "2027-02"])
        self.assertEqual(sum(i.centavos for i in itens), compra.centavos)

    def test_previa_so_distribui_livres(self):
        fixas = {1: 10000, 3: 5000}
        self.assertEqual(distribuir(25001, 4, fixas), (10000, 5001, 5000, 5000))
        self.assertEqual(fixas, {1: 10000, 3: 5000})
        self.assertEqual(distribuir(900, 1, {1: 900}), (900,))
        for total, n in [(14999, 4), (25001, 2)]:
            with self.assertRaises(ValueError):
                distribuir(total, n, fixas)

    def test_divergencia_e_confirmacao(self):
        compra = Dados(Natureza.DESPESA, 30000, date(2026, 1, 10), "2026-01")
        itens = parcelar(compra, 3)
        with Livro() as livro:
            livro.gravar_aceitos(list(zip("abc", itens)), datetime(2026, 1, 11))
            cobranca = replace(itens[0], centavos=10100)
            self.assertEqual(livro.relatorio("2026-01").despesas, 10000)
            for _ in range(2):
                livro.confirmar("a", cobranca, livro.novo_envio())
                self.assertEqual([livro.relatorio(i.billing_month).despesas for i in itens],
                                 [10100, 10000, 10000])
            self.assertEqual(livro.obter("a").anterior, itens[0])
            for chave in "bc":
                self.assertIsNone(livro.obter(chave).anterior)

    def test_revisao_parcela(self):
        from revisao import RevisaoParcela

        itens = parcelar(Dados(Natureza.DESPESA, 30000, date(2026, 1, 10), "2026-01"), 3)
        with Livro() as livro:
            livro.gravar_aceitos(zip("abc", itens), datetime(2026, 1, 11))
            tela = RevisaoParcela(livro, "a", replace(itens[0], centavos=10100), livro.novo_envio())
            html = tela.responder("GET")
            for texto in ("Valor divergente", "Provisório · R$ 100,00", "Cobrado · R$ 101,00"):
                self.assertIn(texto, html)
            with self.assertRaises(ValueError):
                tela.responder("POST", b"acao=confirmar&centavos=1")
            self.assertEqual(livro.resumo("2026-01"), (10000, 1))
            for _ in range(2):
                self.assertIn("Parcela vinculada", tela.responder("POST", b"acao=confirmar"))
            self.assertEqual(len(livro.historico("a")), 1)
            self.assertEqual([livro.resumo(i.billing_month) for i in itens],
                             [(10100, 1), (10000, 1), (10000, 1)])
            livro.desfazer("a")
            with self.assertRaisesRegex(ValueError, "reenvio"):
                tela.responder("POST", b"acao=confirmar")

    def test_soma_e_residuo_em_todas_as_divisoes(self):
        for n in range(1, 61):
            for resto in range(n):
                total = 10000 * n + resto
                valores = distribuir(total, n)
                self.assertEqual(valores, (10000 + resto,) + (10000,) * (n - 1))
                self.assertEqual(sum(valores), total)

    def test_vinculo_por_posicao_auditoria_e_reversao(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from revisao import RevisaoParcela

        compra = Dados(Natureza.DESPESA, 30000, date(2026, 11, 25), "2026-12")
        itens = parcelar(compra, 3)
        for i, chave in enumerate("abc"):
            with self.subTest(posicao=i+1), TemporaryDirectory(dir=Path(__file__).parent) as pasta:
                arquivo = Path(pasta)/"parcelas.db"
                cobranca = replace(itens[i], centavos=10100)
                with Livro(arquivo) as livro:
                    livro.gravar_aceitos(zip("abc", itens), datetime(2026, 11, 26))
                    envio = livro.novo_envio()
                    tela = RevisaoParcela(livro, chave, cobranca, envio)
                    card = tela.relatorio_em_revisao()
                    self.assertEqual(card["nome"], "MonthlyReportCard")
                    self.assertEqual(card["props"]["competencia"], itens[i].billing_month)
                    self.assertEqual(card["props"]["despesasCentavos"], 10000)
                    self.assertEqual(card["props"]["divergencias"], [
                        dict(lancamentoId=chave, valorRegistradoCentavos=10000,
                             valorCobradoCentavos=10100)])
                    self.assertFalse(livro.historico(chave))
                    tela.responder("POST", b"acao=confirmar")
                    with self.assertRaisesRegex(ValueError, "alterada"):
                        tela.relatorio_em_revisao()
                    livro.editar(chave, categoria="Casa", descricao="Compra")
                with Livro(arquivo) as livro:
                    for k, item in zip("abc", itens):
                        self.assertEqual(livro.resumo(item.billing_month),
                                         (10100 if k == chave else 10000, 1))
                        if k != chave:
                            self.assertIsNone(livro.obter(k).anterior)
                            self.assertFalse(livro.historico(k))
                    restaurada = livro.desfazer(chave)
                    self.assertEqual(restaurada.dados, itens[i])
                    self.assertEqual((restaurada.categoria, restaurada.descricao), ("Casa", "Compra"))
                    self.assertEqual([livro.resumo(x.billing_month) for x in itens], [(10000, 1)]*3)
                    antiga = RevisaoParcela(livro, chave, cobranca, envio)
                    with self.assertRaisesRegex(ValueError, "reenvio"):
                        antiga.responder("GET")
                    nova = RevisaoParcela(livro, chave, cobranca, livro.novo_envio())
                    self.assertIn("Valor divergente", nova.responder("GET"))
