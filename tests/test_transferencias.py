from datetime import datetime
from io import BytesIO
from unittest import TestCase

from arquivos import importar
from competencia import Livro
from revisao import Lote
from transferencias import operar


class Transferencias(TestCase):
    def setUp(self):
        self.livro = self.enterContext(Livro())

    def importar(self, conta, texto, decisoes=None):
        raw = ('data,descricao,valor\n'+texto).encode()
        formato, itens = importar(raw, 'extrato', conta)
        lote = Lote(self.livro, BytesIO(raw), formato, itens)
        self.addCleanup(lote._descartar)
        lote.confirmar([], datetime.now(), decisoes=decisoes)
        return lote.quantidade_confirmadas

    def acao(self, nome, **campos):
        s, = operar(self.livro, {})
        return operar(self.livro, dict(acao=nome, saida=s['id'], versao=s['versao'], **campos))

    def preparar(self, valor='495.00', adicional=''):
        self.importar('Origem', '2001-01-31,Pix enviado,-500.00'+adicional, {'1':1})
        with self.assertRaises(ValueError):
            self.acao('destino', apelido='origem')
        resumo_anterior = self.livro.resumo('2001-01')
        self.acao('destino', apelido='Reserva')
        pendente, = operar(self.livro, {})
        self.assertEqual(pendente['interno'], 50000)
        self.assertFalse(pendente['candidatas'])
        self.assertEqual(self.livro.resumo('2001-01'), resumo_anterior)
        self.importar('Reserva', '2001-02-02,Pix recebido,'+valor, {'1':1})
        s, = operar(self.livro, {})
        e, = s['candidatas']
        return s, e

    def test_tarifa_e_reversao(self):
        s,e = self.preparar()
        self.assertEqual(e['diferenca'],500)
        with self.assertRaises(ValueError):
            self.acao('vincular', entrada=e['id'], diferenca=500)
        self.assertEqual(self.livro.resumo('2001-01'),(0,0))
        self.acao('vincular', entrada=e['id'], diferenca=500, tarifa='gerar')
        self.assertEqual(self.livro.resumo('2001-01'),(500,1))
        self.assertEqual(self.livro.relatorio('2001-02').receitas,0)
        self.assertEqual(operar(self.livro,{})[0]['interno'],49500)
        with self.assertRaises(ValueError):
            operar(self.livro,dict(acao='desvincular',saida=s['id'],versao=s['versao']))
        self.acao('desvincular')
        self.assertEqual(self.livro.resumo('2001-01'),(0,0))
        t, = operar(self.livro,{})
        self.assertEqual(t['interno'],50000)
        self.assertEqual(t['candidatas'][0]['id'],e['id'])
        auditoria = self.livro.db.execute(
            "SELECT saida, acao FROM auditoria_transferencias ORDER BY id")
        self.assertEqual([tuple(r) for r in auditoria],
                         [(s['id'], acao) for acao in ('destino', 'vincular', 'desvincular')])
        self.assertEqual(self.livro.relatorio('2001-01').despesas, 0)
        self.assertEqual(self.livro.relatorio('2001-02').receitas, 0)

    def test_tarifa_no_extrato_posterior(self):
        s,e = self.preparar()
        raw = b"data,descricao,valor\n2001-01-31,Tarifa de Pix,-5.00"
        formato, itens = importar(raw, "extrato", "Origem")
        antes = Lote(self.livro, BytesIO(raw), formato, itens)
        self.addCleanup(antes._descartar)
        self.acao('vincular', entrada=e['id'], diferenca=500, tarifa='gerar')
        with self.assertRaises(ValueError):
            antes.confirmar([], datetime.now())
        depois = Lote(self.livro, BytesIO(raw), formato, itens)
        self.addCleanup(depois._descartar)
        self.assertEqual(depois.pendentes, {"1"})
        self.assertNotIn("1", depois.revisoes)
        depois.confirmar(["1"], datetime.now())
        self.assertEqual(self.livro.resumo("2001-01"), (500,1))

    def test_tarifa_explicita(self):
        s,e = self.preparar(adicional='\n2001-01-31,Tarifa de Pix,-5.00')
        t, = e['tarifas']
        with self.assertRaises(ValueError):
            self.acao('vincular',entrada=e['id'],diferenca=500,tarifa='gerar')
        self.acao('vincular',entrada=e['id'],diferenca=500,tarifa=t['id'])
        self.assertEqual(self.livro.resumo('2001-01'),(500,1))
        self.acao('desvincular')
        self.assertEqual(self.livro.resumo('2001-01'),(500,1))

    def test_mes_principal(self):
        s,e = self.preparar('500.00')
        self.acao('vincular',entrada=e['id'],diferenca=0)
        t, = operar(self.livro,{})
        self.assertEqual(t['dia'],'2001-01-31')
        self.assertEqual(t['diaEntrada'],'2001-02-02')
        self.assertEqual(self.livro.resumo('2001-01'),(0,0))

    def test_duas_saidas_disputam_a_mesma_entrada(self):
        self.importar('Origem', '2001-01-30,Pix A,-500.00\n2001-01-31,Pix B,-500.00',
                      {'1': 1, '2': 1})
        self.importar('Reserva', '2001-02-02,Pix recebido,495.00', {'1': 1})
        for s in operar(self.livro, {}):
            operar(self.livro, dict(acao='destino', saida=s['id'], versao='', apelido='Reserva'))
        a, b = operar(self.livro, {})
        entrada = a['candidatas'][0]['id']
        pedido = dict(acao='vincular', entrada=entrada, diferenca=500, tarifa='gerar')
        operar(self.livro, dict(pedido, saida=a['id'], versao=a['versao']))
        with self.assertRaisesRegex(ValueError, 'Entrada indisponível'):
            operar(self.livro, dict(pedido, saida=b['id'], versao=b['versao']))
        self.assertEqual(self.livro.resumo('2001-01'), (500, 1))
        vinculada, pendente = operar(self.livro, {})
        self.assertEqual(pendente['candidatas'], [])
        operar(self.livro, dict(acao='desvincular', saida=a['id'], versao=vinculada['versao']))
        operar(self.livro, dict(pedido, saida=b['id'], versao=b['versao']))
        self.assertEqual(self.livro.resumo('2001-01'), (500, 1))

    def test_entrada_maior(self):
        s,e = self.preparar('510.00')
        with self.assertRaises(ValueError):
            self.acao('vincular',entrada=e['id'],diferenca=-1000,tarifa='gerar')
        self.assertEqual(self.livro.resumo('2001-01'),(0,0))

    def test_encargos(self):
        self.importar('A', '2001-01-01,IOF,-1.00\n2001-01-02,Multa por atraso,-2.00\n'
                      '2001-01-03,Juros de mora,-3.00\n2001-01-04,Restituição de juros,1.00')
        self.assertEqual(self.livro.resumo('2001-01'),(600,3))
        self.assertEqual(self.livro.relatorio('2001-01').receitas,100)
        self.assertEqual(self.livro.db.execute('SELECT count(*) FROM encargos_documento').fetchone()[0],4)
