"""Pagamentos de cartão. A competência da fatura é independente da data do pagamento."""
from datetime import date, datetime
import re

from arquivos import hash_campos
from avulsa import normalizar
from competencia import Dados, Natureza


def identidade(tipo, apelido):
    nome = normalizar(apelido) if isinstance(apelido, str) else ""
    if not nome or len(nome) > 64:
        raise ValueError("Informe os apelidos da origem e do cartão usados na importação.")
    return hash_campos(tipo, nome)


def listar(db):
    return [dict(r) for r in db.execute("""
        SELECT p.numero, p.chave, p.fatura, p.saida IS NOT NULL AS saida,
               p.credito IS NOT NULL AS credito, l.centavos, l.transaction_date AS dia,
               p.origem IS NOT NULL AS temOrigem, p.cartao IS NOT NULL AS temCartao
        FROM pagamentos p JOIN lancamentos_ativos l USING(chave)
        ORDER BY l.transaction_date DESC, p.numero DESC
    """)]


def operar(livro, pedido):
    db = livro.db
    if pedido == {}:
        return listar(db)
    agora = datetime.now().astimezone()
    with db:
        db.execute("BEGIN IMMEDIATE")
        if pedido["acao"] == "registrar":
            referencia = pedido["referencia"]
            if not isinstance(referencia, str) or not re.fullmatch("[0-9a-f]{32}", referencia):
                raise ValueError("Identificação do pedido inválida.")
            chave = "pagamento:" + referencia
            origem = identidade("extrato", pedido["origem"])
            cartao = identidade("fatura", pedido["cartao"])
            valor = pedido["centavos"]
            if type(valor) is not int or not 0 < valor <= 10**14:
                raise ValueError("Informe um valor positivo em centavos.")
            try:
                dia = date.fromisoformat(pedido["dia"])
            except (ValueError, TypeError):
                raise ValueError("Informe uma data de pagamento válida.") from None
            dados = Dados(Natureza.PAGAMENTO, valor, dia, dia.isoformat()[:7])
            existente = db.execute("SELECT origem,cartao FROM pagamentos WHERE chave=?", (chave,)).fetchone()
            if existente:
                if tuple(existente) != (origem, cartao) or livro.obter(chave).dados != dados:
                    raise ValueError("Este pedido já foi confirmado com outros dados.")
                return listar(db)
            livro._inserir([(chave, dados)], agora, {chave: ("Pagamento de fatura", "Pagamento de cartão")})
            db.execute("INSERT INTO pagamentos(chave,origem,cartao) VALUES (?,?,?)",
                       (chave, origem, cartao))
        elif pedido["acao"] == "fatura":
            chave = pedido["chave"]
            mes = pedido["mes"]
            if not isinstance(mes, str) or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", mes) or mes.startswith("0000"):
                raise ValueError("Informe a competência da fatura no formato AAAA-MM.")
            cartao = identidade("fatura", pedido["cartao"])
            origem = identidade("extrato", pedido["origem"])
            cursor = db.execute("""
                UPDATE pagamentos SET fatura=?, cartao=?, origem=?
                WHERE chave=? AND fatura IS ? AND (cartao IS NULL OR cartao=?)
                  AND (origem IS NULL OR origem=?)
            """, (mes, cartao, origem, chave, pedido["anterior"], cartao, origem))
            if not cursor.rowcount:
                raise ValueError("Confira os apelidos e atualize a lista de pagamentos.")
        else:
            raise ValueError("Ação de pagamento inválida.")
        livro.auditar_pagamento(chave, pedido["acao"], agora)
        return listar(db)
