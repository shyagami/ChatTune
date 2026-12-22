"""Prévia e confirmação atômica da edição de uma compra parcelada."""
from datetime import datetime
from hashlib import sha256
import json

from competencia import Dados, Natureza
from parcelas import distribuir, parcelar


def listar(livro):
    return [dict(r) for r in livro.db.execute("""
        SELECT compra, COUNT(*) AS quantidade, SUM(centavos) AS total,
               MIN(transaction_date) AS dia
        FROM parcelas JOIN lancamentos USING(chave)
        GROUP BY compra ORDER BY dia DESC, compra
    """)]


def _estado(livro, compra):
    return [dict(r) for r in livro.db.execute("""
        SELECT p.chave, posicao, quantidade, origem, centavos, billing_month,
               transaction_date, valor_anterior, data_anterior, mes_anterior,
               categoria, descricao, created_at
        FROM parcelas p JOIN lancamentos USING(chave)
        WHERE compra=? ORDER BY posicao
    """, (compra,))]


def editar(livro, compra, total, quantidade, versao=None):
    if (not isinstance(compra, str) or type(total) is not int or not 0 < total <= 2**53-1
            or type(quantidade) is not int or not 1 <= quantidade <= 999):
        raise ValueError("Informe um total positivo e de 1 a 999 parcelas.")
    db = livro.db
    with db:
        db.execute("BEGIN IMMEDIATE" if versao is not None else "BEGIN")
        antes = _estado(livro, compra)
        if not antes or len(antes) != antes[0]["quantidade"]:
            raise ValueError("Compra indisponível. Atualize a lista.")
        fixas = {r["posicao"]: r["centavos"] for r in antes
                 if r["origem"] is not None or r["valor_anterior"] is not None}
        valores = distribuir(total, quantidade, fixas)
        if min(valores) < 1:
            raise ValueError("Cada parcela deve ter pelo menos um centavo.")
        inicial = livro.obter(antes[0]["chave"])
        base = inicial.anterior or inicial.dados
        meses = parcelar(base, quantidade)
        previa = [dict(posicao=i, valor=n, vinculada=i in fixas,
                       mes=antes[i-1]["billing_month"] if i <= len(antes) else meses[i-1].billing_month,
                       anterior=antes[i-1]["centavos"] if i <= len(antes) else None)
                  for i, n in enumerate(valores, 1)]
        assinatura = sha256(json.dumps([compra, antes, previa]).encode()).hexdigest()
        if versao is None:
            return dict(versao=assinatura, previa=previa, removidas=len(antes[quantidade:]))
        if assinatura != versao:
            raise ValueError("A compra ou os valores mudaram. Gere outra prévia.")
        if tuple(r["centavos"] for r in antes) == valores:
            raise ValueError("Os valores e a quantidade já estão atualizados.")
        for r in antes[quantidade:]:
            chave = r["chave"]
            if db.execute("SELECT 1 FROM conciliacoes WHERE destino=?", (chave,)).fetchone():
                raise ValueError("Há uma conciliação nesta parcela.")
            db.execute("DELETE FROM parcelas WHERE chave=?", (chave,))
            db.execute("DELETE FROM lancamentos WHERE chave=?", (chave,))
        db.execute("UPDATE parcelas SET quantidade=? WHERE compra=?", (quantidade, compra))
        agora = datetime.now().astimezone()
        for i, n in enumerate(valores, 1):
            if i in fixas:
                continue
            if i <= len(antes):
                db.execute("UPDATE lancamentos SET centavos=? WHERE chave=?", (n, antes[i-1]["chave"]))
            else:
                chave = f"parcela:{len(compra)}:{compra}:{i}"
                dados = Dados(Natureza.DESPESA, n, base.transaction_date, meses[i-1].billing_month)
                if db.execute("SELECT 1 FROM lancamentos WHERE chave=?", (chave,)).fetchone():
                    raise ValueError("Parcela já registrada.")
                livro._inserir([(chave, dados)], agora)
                db.execute("INSERT INTO parcelas VALUES (?,?,?,?,NULL)", (chave, compra, i, quantidade))
        db.execute("""CREATE TABLE IF NOT EXISTS auditoria_parcelamentos (
            id INTEGER PRIMARY KEY, compra TEXT NOT NULL, instante TEXT NOT NULL,
            antes TEXT NOT NULL, depois TEXT NOT NULL) STRICT""")
        db.execute("INSERT INTO auditoria_parcelamentos(compra,instante,antes,depois) VALUES (?,?,?,?)",
                   (compra, agora.isoformat(), json.dumps(antes), json.dumps(_estado(livro, compra))))
        return dict(confirmado=True)
