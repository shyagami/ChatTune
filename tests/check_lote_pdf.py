"""Teste opcional do anexo real em base isolada, sem imprimir dados da fatura."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
from competencia import Livro
from lote_pdf import Lotes

root = Path(__file__).resolve().parents[1]
pdf = (root/".privado/fatura.pdf").read_bytes()
digest = sha256(pdf).hexdigest()
with TemporaryDirectory(dir=root/".privado") as pasta:
    banco = Path(pasta)/"teste.db"
    tempo = [0]
    lotes = Lotes(banco,digest,lambda: tempo[0])
    d = lotes.abrir(pdf)
    tempo[0] = 86399
    assert lotes.consultar(d["token"])["restante"] == 1
    tempo[0] += 1
    lotes.limpar()
    assert not lotes.sessoes
    try:
        lotes.confirmar({"token":d["token"]})
        raise AssertionError
    except LookupError:
        pass
    d = lotes.abrir(pdf)
    assert len(d["itens"]) == 14 and not d["confirmadas"]
    # Deixa o parcelamento de fatura pendente. Categorias de teste, não preferências.
    linhas = [dict(id=i, tipo="Despesa" if v>0 else "Pagamento de fatura",
                   cat="Outros" if v>0 else "", conferiuGrupo=True)
              for i,(_,nome,v) in enumerate(d["itens"]) if "parcelamento de fatura" not in nome.lower()]
    pedido = dict(token=d["token"],mes=d["competencia"],linhas=linhas)
    for erro in (dict(linhas[-1],cat="Inválida"),dict(linhas[-1],conferiuGrupo=False),linhas[0]):
        try:
            lotes.confirmar(dict(pedido,linhas=linhas[:-1]+[erro]))
            raise AssertionError
        except ValueError:
            pass
    with Livro(banco) as livro:
        assert livro.resumo(pedido["mes"])==(0,0)
    recibo = lotes.confirmar(pedido)
    assert lotes.confirmar(pedido)==recibo
    assert "itens" not in lotes.consultar(d["token"])
    assert recibo["gravadas"]==13 and recibo["pendentes"]==1
    assert recibo["despesas"]==sum(max(0,d["itens"][x["id"]][2]) for x in linhas)
    with Livro(banco) as livro:
        assert livro.db.execute("SELECT COUNT(*) FROM lancamentos").fetchone()[0]==13
        assert livro.db.execute("SELECT COUNT(*) FROM lancamentos WHERE categoria='Outros'").fetchone()[0]==12
    novo = Lotes(banco,digest).abrir(pdf)
    assert novo["confirmadas"]==13 and len(novo["itens"])==1
    assert "parcelamento de fatura" in novo["itens"][0][1].lower()
    print("OK: 24 h, validação, 13/14, categorias, totais, repetição, reabertura e reenvio")

    # Segunda base isolada, com uma compra provisória antes do envio.
    from datetime import date, datetime
    from competencia import Dados, Natureza
    banco = Path(pasta)/"parcelas.db"
    mes = pedido["mes"]
    with Livro(banco) as livro:
        compra = Dados(Natureza.DESPESA, 30000, date.fromisoformat(mes+"-01"), mes)
        chaves = livro.gravar_compra("Compra de teste", compra, 3, datetime.now())
    lotes = Lotes(banco, digest)
    d = lotes.abrir(pdf)
    assert "_revisao" not in d
    json.dumps(d)
    opcoes = {p["posicao"]: p["id"] for p in d["parcelas"]}
    a,b = [x for x in linhas if x["tipo"]=="Despesa"][:2]
    def enviar(*itens):
        return lotes.confirmar(dict(token=d["token"], mes=mes, linhas=list(itens)))
    vinculada = dict(a, parcela=opcoes[1])
    for invalido in ([a], [dict(a, parcela=opcoes[2])], [dict(a, parcela="inexistente")],
                     [vinculada, dict(b, parcela=opcoes[1])]):
        try:
            enviar(*invalido)
            raise AssertionError
        except ValueError:
            pass
    with Livro(banco) as livro:
        assert livro.resumo(mes)==(10000,1)
        assert not livro.historico(chaves[0])
    nova = dict(b, parcela="nova")
    recibo = enviar(vinculada,nova)
    assert enviar(vinculada,nova)==recibo
    assert recibo["gravadas"]==recibo["quantidade"]==2
    assert recibo["despesas"]==sum(d["itens"][x["id"]][2] for x in (a,b))
    assert Lotes(banco,digest).abrir(pdf)["confirmadas"]==2
    with Livro(banco) as livro:
        assert livro.obter(chaves[0]).categoria==a["cat"]
        assert livro.desfazer(chaves[0]).dados.centavos==10000
    assert Lotes(banco,digest).abrir(pdf)["confirmadas"]==1
    print("OK: seleção, competência, conflito, categoria, reenvio e reversão de parcela")
