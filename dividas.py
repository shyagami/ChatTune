"""Conciliação de empréstimos e histórico do principal efetivamente amortizado."""
from datetime import date, datetime
import re

from avulsa import normalizar


def listar(db):
    contratos = {}
    for r in db.execute("SELECT id,nome,principal,condicoes FROM dividas ORDER BY id DESC"):
        contratos[r["id"]] = dict(r, entradas=[], pagamentos=[], saldo=r["principal"])
    livres = []
    for r in db.execute("""
        SELECT l.chave, l.transaction_date AS dia, l.centavos, l.descricao,
               coalesce(o.conta, nullif(l.conta,'')) AS origem, e.contrato
        FROM lancamentos_ativos l
        LEFT JOIN origens_documento o ON o.chave=l.chave
        LEFT JOIN entradas_divida e ON e.chave=l.chave
        WHERE l.natureza='emprestimo' AND l.centavos>0
        ORDER BY l.transaction_date, l.chave
    """):
        entrada = dict(r)
        contrato = entrada.pop("contrato")
        destino = livres if contrato is None else contratos[contrato]["entradas"]
        destino.append(entrada)
    for r in db.execute("""
        SELECT contrato,dia,amortizacao,juros,encargos
        FROM pagamentos_divida ORDER BY contrato,dia,id
    """):
        c = contratos[r["contrato"]]
        c["saldo"] -= r["amortizacao"]
        c["pagamentos"].append(dict(r, saldo=c["saldo"]))
    return dict(livres=livres, contratos=list(contratos.values()))


def valor(pedido, campo):
    n = pedido.get(campo)
    if type(n) is not int or not 0 <= n <= 10**14:
        raise ValueError("Confira os valores em centavos. Use zero para componentes ausentes.")
    return n


def vincular(db, pedido, agora):
    chave = pedido["chave"]
    entrada = db.execute("""
        SELECT centavos,transaction_date FROM lancamentos_ativos
        WHERE chave=? AND natureza='emprestimo' AND centavos>0
    """, (chave,)).fetchone()
    if (not entrada or tuple(entrada) != (valor(pedido, "recebido"), pedido["dia"])
            or db.execute("SELECT 1 FROM entradas_divida WHERE chave=?", (chave,)).fetchone()):
        raise ValueError("Entrada indisponível ou alterada. Atualize a lista.")
    if pedido["acao"] == "criar":
        principal = valor(pedido, "principal")
        nome = pedido["nome"].strip()
        condicoes = pedido["condicoes"].strip()
        identidade = normalizar(nome)
        if not identidade or len(nome) > 64 or not condicoes or len(condicoes) > 500:
            raise ValueError("Informe um apelido e as condições do contrato.")
        if pedido.get("confirmado") is not True or not principal:
            raise ValueError("Confirme o principal positivo e as condições do contrato.")
        if db.execute("SELECT 1 FROM dividas WHERE identidade=?", (identidade,)).fetchone():
            raise ValueError("Este apelido já existe. Confira se é o mesmo contrato.")
        contrato = db.execute("""
            INSERT INTO dividas(nome,identidade,principal,condicoes,criado) VALUES (?,?,?,?,?)
        """, (nome, identidade, principal, condicoes, agora)).lastrowid
    else:
        contrato = pedido["contrato"]
        if type(contrato) is not int or not 0 < contrato < 2**53 or not db.execute(
                "SELECT 1 FROM dividas WHERE id=?", (contrato,)).fetchone():
            raise ValueError("Selecione um contrato existente.")
    db.execute("INSERT INTO entradas_divida VALUES (?,?,?)", (chave, contrato, agora))


def pagar(db, pedido, agora):
    contrato = pedido["contrato"]
    ref = pedido["referencia"]
    if (type(contrato) is not int or not 0 < contrato < 2**53 or
            not isinstance(ref, str) or not re.fullmatch("[0-9a-f]{32}", ref)):
        raise ValueError("Identificação de pagamento inválida.")
    try:
        dia = date.fromisoformat(pedido["dia"]).isoformat()
    except (TypeError, ValueError):
        raise ValueError("Confira a data do pagamento.") from None
    partes = tuple(valor(pedido, k) for k in ("amortizacao", "juros", "encargos"))
    if not sum(partes) or sum(partes) != valor(pedido, "total"):
        raise ValueError("O valor pago deve ser positivo e igual à soma dos componentes.")
    dados = (contrato, dia, *partes)
    anterior = db.execute("""
        SELECT contrato,dia,amortizacao,juros,encargos FROM pagamentos_divida WHERE referencia=?
    """, (ref,)).fetchone()
    if anterior:
        if tuple(anterior) != dados:
            raise ValueError("Este pagamento já foi registrado com outros dados.")
        return
    estado = db.execute("""
        SELECT d.principal-coalesce(sum(p.amortizacao),0) AS saldo, count(p.id) AS versao,
               (SELECT min(l.transaction_date) FROM entradas_divida e
                JOIN lancamentos_ativos l USING(chave) WHERE e.contrato=d.id) AS inicio
        FROM dividas d LEFT JOIN pagamentos_divida p ON p.contrato=d.id
        WHERE d.id=? GROUP BY d.id
    """, (contrato,)).fetchone()
    if not estado or type(pedido.get("versao")) is not int or estado["versao"] != pedido["versao"]:
        raise ValueError("O histórico mudou. Atualize e confira o pagamento.")
    if not estado["inicio"] or dia < estado["inicio"] or dia > date.today().isoformat():
        raise ValueError("Use uma data entre a primeira entrada e hoje.")
    if partes[0] > estado["saldo"]:
        raise ValueError("A amortização excede o principal em aberto.")
    db.execute("""
        INSERT INTO pagamentos_divida(referencia,contrato,dia,amortizacao,juros,encargos,criado)
        VALUES (?,?,?,?,?,?,?)
    """, (ref, *dados, agora))


def operar(livro, pedido):
    db = livro.db
    with db:
        if pedido == {}:
            db.execute("BEGIN")
            return listar(db)
        db.execute("BEGIN IMMEDIATE")
        agora = datetime.now().astimezone().isoformat()
        if pedido["acao"] in ("criar", "vincular"):
            vincular(db, pedido, agora)
        elif pedido["acao"] == "pagar":
            pagar(db, pedido, agora)
        else:
            raise ValueError("Operação de dívida inválida.")
        return listar(db)
