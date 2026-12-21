"""Homologação restrita ao PDF autorizado. O arquivo não é armazenado."""
from datetime import date, datetime
from hashlib import sha256
import json
from secrets import token_urlsafe
from time import monotonic
from competencia import Dados, Livro, Natureza
from nubank_previa import conferir

MESES = "JAN FEV MAR ABR MAI JUN JUL AGO SET OUT NOV DEZ".split()
TIPOS = {"Despesa": Natureza.DESPESA, "Pagamento de fatura": Natureza.PAGAMENTO,
         "Transferência": Natureza.TRANSFERENCIA}
CATEGORIAS = {"Moradia", "Alimentação", "Transporte", "Saúde", "Educação",
              "Lazer e viagens", "Compras pessoais", "Tecnologia e serviços digitais",
              "Família e dependentes", "Impostos e taxas", "Encargos financeiros", "Outros"}


class Lotes:
    """Acesso serial pelo HTTPServer. Sessões e recibos expiram após 24 h."""
    def __init__(self, banco, permitido, relogio=monotonic):
        self.banco, self.permitido, self.agora = banco, permitido, relogio
        self.sessoes = {}
        with Livro(banco):
            pass

    def limpar(self):
        for token, (fim, _) in list(self.sessoes.items()):
            if self.agora() >= fim:
                del self.sessoes[token]

    def consultar(self, token):
        self.limpar()
        if token not in self.sessoes:
            raise LookupError
        fim, dados = self.sessoes[token]
        publico = dict(dados, restante=max(0, fim-self.agora()))
        publico.pop("_revisao", None)
        return publico

    def abrir(self, pdf):
        self.limpar()
        if sha256(pdf).hexdigest() != self.permitido or len(self.sessoes) >= 128:
            raise ValueError
        d = conferir(pdf)
        # O índice distingue duas compras idênticas no mesmo arquivo imutável.
        ids = [sha256(f"{self.permitido}:{i}".encode()).hexdigest() for i in range(len(d["itens"]))]
        with Livro(self.banco) as livro:
            envio = livro.novo_envio()
            gravadas = {}
            for origem in ids:
                try:
                    gravadas[origem] = livro.obter(livro.destino(origem)).dados.billing_month
                except KeyError:
                    continue
            previa = {}
            d["parcelas"] = []
            for r in livro.candidatas():
                dados = livro.obter(r["chave"]).dados
                ident = token_urlsafe(12)
                previa[ident] = (r["chave"], dados)
                d["parcelas"].append(dict(id=ident, mes=dados.billing_month,
                    compra=r["compra"], posicao=r["posicao"], quantidade=r["quantidade"],
                    valor=dados.centavos, data=dados.transaction_date.isoformat()))
            d["_revisao"] = (envio, previa)
        d["referencia"] = d["competencia"]
        meses = {gravadas[k] for k in ids if k in gravadas}
        if meses:
            d["competencia"] = meses.pop()
        if not d["referencia"]:
            raise ValueError
        indices = [i for i,k in enumerate(ids) if k not in gravadas]
        d["confirmadas"] = len(ids)-len(indices)
        d["ids"] = [ids[i] for i in indices]
        for campo in ("itens","grupos"):
            d[campo] = [d[campo][i] for i in indices]
        d["diferencas"] = [a for a in d["diferencas"] if a[0] in d["grupos"]]
        d["token"] = token_urlsafe(32)
        self.sessoes[d["token"]] = self.agora()+86400, d
        return self.consultar(d["token"])

    def confirmar(self, pedido):
        token = pedido["token"]
        d = self.consultar(token)
        assinatura = sha256(json.dumps(pedido,sort_keys=True).encode()).hexdigest()
        if "recibo" in d:
            if assinatura != d["assinatura"]:
                raise ValueError
            return d["recibo"]
        mes = pedido["mes"]
        if d["confirmadas"] and mes != d["competencia"]:
            raise ValueError
        ano, fechamento = map(int, d["referencia"].split("-"))
        envio, previa = self.sessoes[token][1]["_revisao"]
        candidatas = {k: v for k, v in previa.items() if v[1].billing_month == mes}
        linhas, detalhes, vinculos = [], {}, []
        for item in pedido["linhas"]:
            i = item["id"]
            if type(i) is not int or not 0 <= i < len(d["itens"]):
                raise ValueError
            k = d["ids"][i]
            if k in detalhes:
                raise ValueError
            data, nome, valor = d["itens"][i]
            if any(g == d["grupos"][i] for g, *_ in d["diferencas"]) and item["conferiuGrupo"] is not True:
                raise ValueError
            tipo, cat = TIPOS[item["tipo"]], item["cat"]
            if tipo == Natureza.DESPESA:
                if valor <= 0 or cat not in CATEGORIAS:
                    raise ValueError
            elif cat or (tipo == Natureza.PAGAMENTO and valor >= 0):
                raise ValueError
            dia, sigla = data.split()
            m = MESES.index(sigla)+1
            dados = Dados(tipo,abs(valor),date(ano-int(m>fechamento),m,int(dia)),mes)
            escolha = item.get("parcela", "")
            if tipo == Natureza.DESPESA and candidatas:
                if escolha == "nova":
                    linhas.append((k, dados))
                elif escolha in candidatas:
                    chave, provisoria = candidatas[escolha]
                    vinculos.append((k, chave, provisoria, dados))
                else:
                    raise ValueError
            elif escolha:
                raise ValueError
            else:
                linhas.append((k, dados))
            detalhes[k] = (cat,nome)
        if not detalhes:
            raise ValueError
        with Livro(self.banco) as livro:
            atuais = {r[0] for r in livro.db.execute("""
                SELECT chave FROM lancamentos UNION SELECT origem FROM parcelas WHERE origem IS NOT NULL
            """)}
            if atuais.intersection(d["ids"]):
                raise ValueError
            livro.gravar_aceitos(linhas,datetime.now().astimezone(),detalhes=detalhes,
                                 vinculos=vinculos, envio=envio)
            total, quantidade = livro.resumo(mes)
        recibo = dict(gravadas=len(detalhes), pendentes=len(d["itens"])-len(detalhes),
                      despesas=total, quantidade=quantidade, mes=mes)
        # Só há um PDF autorizado. Descartar prévias antigas também em outras abas.
        for outro, (_, sessao) in list(self.sessoes.items()):
            if outro != token and "itens" in sessao:
                del self.sessoes[outro]
        self.sessoes[token] = self.sessoes[token][0], dict(recibo=recibo,assinatura=assinatura)
        return recibo
