"""Integração local com Ollama e servidor ChatTune. Apenas exemplos fictícios."""
from http.client import HTTPConnection
from io import BytesIO
import json
from pathlib import Path
from secrets import token_hex
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from competencia import Livro
from sse import Servidor


def pdf_teste():
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    escritor = PdfWriter()
    pagina = escritor.add_blank_page(width=620, height=600)
    fonte = DictionaryObject({NameObject("/Type"):NameObject("/Font"),
                              NameObject("/Subtype"):NameObject("/Type1"),
                              NameObject("/BaseFont"):NameObject("/Courier")})
    pagina[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"):DictionaryObject({NameObject("/F"):fonte})})
    conteudo = DecodedStreamObject()
    conteudo.set_data(b"BT /F 10 Tf 20 550 Td (Memo           Debit           Booked on) Tj "
                      b"0 -18 Td (Cafe Teste     -12.30          2026-06-01) Tj ET")
    pagina[NameObject("/Contents")] = conteudo
    arquivo = BytesIO()
    escritor.write(arquivo)
    return arquivo.getvalue()


def xlsx_teste():
    arquivo = BytesIO()
    with ZipFile(arquivo, "w") as z:
        z.writestr("xl/workbook.xml","<workbook/>")
        linhas = []
        for i, valores in enumerate([("Quando","Favorecido","Quantia"),("01/06/2026","Cafe Teste","-12.30")],1):
            colunas = [f'<c r="{l}{i}" t="inlineStr"><is><t>{v}</t></is></c>' for l,v in zip("ABC",valores)]
            linhas.append("<row>"+"".join(colunas)+"</row>")
        z.writestr("xl/worksheets/sheet1.xml",'<worksheet xmlns="urn:test">'+"".join(linhas)+"</worksheet>")
    return arquivo.getvalue()


def post(rota, corpo, **headers):
    c = HTTPConnection(*servidor.server_address, timeout=80)
    try:
        c.request("POST", rota, corpo, {"X-ChatTune":"1", **headers})
        r = c.getresponse()
        saida = r.read().decode()
        assert r.status == 200, (r.status, saida[:100])
        return saida
    finally:
        c.close()


def testar(tipo, raw, esperado):
    inicio = monotonic()
    mapa = json.loads(post("/layout",raw))
    print(tipo, mapa, round(monotonic()-inicio,2), "s",flush=True)
    assert [mapa[k] for k in ("data","descricao","valor")] == esperado
    ident = token_hex(16)
    saida = post("/lote/"+ident,raw,**{"X-Documento":"extrato","X-Origem":tipo,
                                      "X-Layout":json.dumps(mapa)})
    assert "event: fim" in saida
    props = servidor.estados[ident]["componente"]["props"]
    assert props["conferirColunas"] and props["linhas"][0]["valorCentavos"] == 1230
    assert "event: fim" in post("/confirmar/"+ident,b'{"conferiuColunas":true,"excluir":[]}')


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, Servidor(Path(tmp)/"teste.db") as servidor:
        Thread(target=servidor.serve_forever,daemon=True).start()
        try:
            testar("csv",b"Quantia;Memo;Dia;Saldo;Channel\n-12,30;Cafe Teste;01/06/2026;400,00;Online\n",[2,1,0])
            testar("xlsx",xlsx_teste(),[0,1,2])
            testar("pdf",pdf_teste(),[2,0,1])
            with Livro(servidor.banco) as livro:
                assert livro.resumo("2026-06") == (3690,3)
        finally:
            servidor.shutdown()
