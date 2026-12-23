"""Conciliação entre contas próprias. Mantém imutáveis as duas linhas bancárias."""
from datetime import datetime
import json
from secrets import token_hex

from arquivos import hash_campos
from avulsa import normalizar
from competencia import Dados, Natureza
from encargos import diferenca_transferencia


def movimentos(db):
    return {r["id"]: dict(r) for r in db.execute("""
        SELECT l.chave AS id, l.transaction_date AS dia, l.descricao AS descricao,
               o.conta, o.valor AS valor, l.billing_month AS mes
        FROM lancamentos_ativos l JOIN origens_documento o USING(chave)
        WHERE l.natureza='transferencia' AND l.centavos=abs(o.valor)
        ORDER BY l.transaction_date DESC,l.chave
    """)}


def tarifas(db, saida, diferenca):
    return [dict(r) for r in db.execute("""
        SELECT l.chave AS id,l.transaction_date AS dia,l.descricao
        FROM lancamentos_ativos l JOIN origens_documento o USING(chave)
        WHERE o.conta=? AND l.natureza='tarifa' AND o.valor=? AND l.centavos=?
          AND abs(julianday(l.transaction_date)-julianday(?))<=3
          AND NOT EXISTS (SELECT 1 FROM transferencias t WHERE t.tarifa=l.chave)
        ORDER BY l.chave
    """, (saida["conta"], -diferenca, diferenca, saida["dia"]))]


def listar(db):
    itens = movimentos(db)
    ligacoes = {r["saida"]: r for r in db.execute("SELECT * FROM transferencias")}
    ocupadas = {r["entrada"] for r in ligacoes.values() if r["entrada"]}
    resultado = []
    for chave, s in itens.items():
        if s["valor"] >= 0:
            continue
        item = dict(id=chave, dia=s["dia"], descricao=s["descricao"], valor=-s["valor"],
                    versao="", candidatas=[])
        resultado.append(item)
        t = ligacoes.get(chave)
        if not t:
            continue
        item.update(versao=t["versao"], interno=t["interno"])
        if t["entrada"]:
            item.update(vinculada=True, diaEntrada=itens[t["entrada"]]["dia"],
                        gerada=bool(t["gerada"]))
            continue
        for e in itens.values():
            if e["conta"] != t["destino"] or e["valor"] <= 0 or e["id"] in ocupadas:
                continue
            dif = diferenca_transferencia(-s["valor"], e["valor"])
            item["candidatas"].append(dict(id=e["id"], dia=e["dia"], descricao=e["descricao"],
                                           valor=e["valor"], diferenca=dif,
                                           tarifas=tarifas(db, s, dif) if dif > 0 else []))
    return resultado


def operar(livro, pedido):
    db = livro.db
    with db:
        if pedido == {}:
            db.execute("BEGIN")
            return listar(db)
        db.execute("BEGIN IMMEDIATE")
        itens = movimentos(db)
        chave = pedido["saida"]
        s = itens.get(chave)
        if not s or s["valor"] >= 0:
            raise ValueError("Selecione uma saída entre contas próprias.")
        bruto = -s["valor"]
        anterior = db.execute("SELECT * FROM transferencias WHERE saida=?", (chave,)).fetchone()
        if pedido.get("versao") != (anterior["versao"] if anterior else ""):
            raise ValueError("A transferência mudou. Atualize a lista.")
        acao = pedido["acao"]
        agora = datetime.now().astimezone()
        versao = token_hex(16)
        if acao == "destino" and (not anterior or not anterior["entrada"]):
            nome = normalizar(pedido["apelido"])
            conta = hash_campos("extrato", nome)
            if not nome or len(nome)>64 or conta == s["conta"]:
                raise ValueError("Use o apelido de outra conta própria.")
            db.execute("""INSERT INTO transferencias(saida,destino,interno,versao)
                VALUES (?,?,?,?) ON CONFLICT(saida) DO UPDATE SET
                destino=excluded.destino,versao=excluded.versao""", (chave, conta, bruto, versao))
        elif acao == "vincular" and anterior and not anterior["entrada"]:
            e = itens.get(pedido["entrada"])
            if (not e or e["valor"] <= 0 or e["conta"] != anterior["destino"]
                    or db.execute("SELECT 1 FROM transferencias WHERE entrada=?", (e["id"],)).fetchone()):
                raise ValueError("Entrada indisponível para esta conta.")
            dif = diferenca_transferencia(bruto, e["valor"])
            if dif < 0 or type(pedido.get("diferenca")) is not int or pedido["diferenca"] != dif:
                raise ValueError("Confira os valores. A diferença não permite este vínculo.")
            tarifa = None
            gerar = False
            if dif:
                opcoes = tarifas(db, s, dif)
                tarifa = pedido.get("tarifa")
                if tarifa == "gerar" and not opcoes:
                    gerar = True
                    tarifa = "tarifa:"+versao
                    origem = livro.obter(chave).dados
                    dados = Dados(Natureza.TARIFA, dif, origem.transaction_date, origem.billing_month)
                    livro._inserir([(tarifa, dados)], agora, {tarifa: ("Tarifas", "Tarifa de transferência")})
                elif tarifa not in [r["id"] for r in opcoes]:
                    raise ValueError("Confirme a tarifa ou confira os lançamentos existentes.")
            db.execute("""UPDATE transferencias SET entrada=?, interno=?, tarifa=?, gerada=?, versao=?
                          WHERE saida=?""", (e["id"], e["valor"], tarifa, gerar, versao, chave))
        elif acao == "desvincular" and anterior and anterior["entrada"]:
            db.execute("""UPDATE transferencias SET entrada=NULL, interno=?, tarifa=NULL,
                       gerada=0, versao=? WHERE saida=?""", (bruto, versao, chave))
            if anterior["gerada"]:
                tarifa = anterior["tarifa"]
                if livro.historico(tarifa):
                    raise ValueError("A tarifa foi alterada. Revise antes de desvincular.")
                db.execute("DELETE FROM lancamentos WHERE chave=? AND natureza='tarifa'", (tarifa,))
        else:
            raise ValueError("Ação indisponível para esta transferência.")
        depois = db.execute("SELECT * FROM transferencias WHERE saida=?", (chave,)).fetchone()
        db.execute("""INSERT INTO auditoria_transferencias(saida,acao,instante,antes,depois)
                     VALUES(?,?,?,?,?)""", (chave, acao, agora.isoformat(),
                     json.dumps(dict(anterior) if anterior else None), json.dumps(dict(depois))))
        return dict(confirmado=True)
