"""Extração local e fronteira de categorização D04. Nenhuma gravação financeira."""
import csv
from dataclasses import dataclass
from datetime import date, datetime
from http.client import HTTPException, HTTPSConnection
from io import StringIO
import json
import re
import subprocess

from importacao import Revisao


@dataclass(frozen=True)
class Proposta:
    data: date
    centavos: int
    descricao: str
    categoria: str


def _executar(comando, entrada):
    return subprocess.run(comando, input=entrada, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, check=True, timeout=20).stdout


def _ocr(imagem):
    dados = _executar(["tesseract", "stdin", "stdout", "-l", "por", "--psm", "6", "tsv"],
                      imagem)
    linhas = {}
    for palavra in csv.DictReader(StringIO(dados.decode()), delimiter="\t", quoting=csv.QUOTE_NONE):
        if palavra["level"] == "5":
            chave = tuple(palavra[k] for k in ("page_num", "block_num", "par_num", "line_num"))
            linhas.setdefault(chave, []).append((palavra["text"], float(palavra["conf"])))
    return [(" ".join(t for t, _ in grupo), all(90 <= c <= 100 for _, c in grupo))
            for grupo in linhas.values()]


def extrair(tipo, original):
    """Uma página por documento neste adaptador. Não truncar PDFs multipágina."""
    if len(original) > 12_000_000:
        return []
    try:
        if tipo == "PDF":
            if not original.startswith(b"%PDF-"):
                return []
            info = _executar(["pdfinfo", "-"], original)
            if not re.search(rb"^Pages:[ \t]+1[ \t]*$", info, re.M):
                return []
            texto = _executar(["pdftotext", "-layout", "-", "-"], original).decode()
            if texto.strip():
                linhas = [(s.strip(), True) for s in texto.splitlines() if s.strip()]
            else:
                linhas = _ocr(_executar(["pdftoppm", "-scale-to", "1500", "-singlefile",
                                         "-png", "-"], original))
        elif original.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
            linhas = _ocr(original)
        else:
            return []
        return [(s, ok) for s, ok in linhas if not re.match(
            r"^(?:titular|cpf|conta|saldo|agência)\s*:", s, re.I)]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, csv.Error):
        return []


def enviar_http(conexao, corpo):
    """POST para adaptador de categorização. Sem redirecionamentos ou upload de arquivo."""
    try:
        conexao.request("POST", "/categorizar", body=corpo,
                        headers={"Content-Type": "application/json"})
        resposta = conexao.getresponse()
        if resposta.status != 200:
            raise ValueError("Categorização indisponível")
        return json.loads(resposta.read(4096))["categoria"]
    finally:
        conexao.close()


def modelo_https(host):
    return lambda corpo: enviar_http(HTTPSConnection(host, timeout=10), corpo)


def processar(texto, confiavel, comerciais, categorias, transporte):
    """O corpo só pode ser reconstruído a partir de um nome comercial local verificado."""
    if not confiavel:
        return Revisao("Extração incerta")
    campos = re.fullmatch(r"([0-9]{2}/[0-9]{2}/[0-9]{4})\s+(.+?)\s+R\$\s*([0-9]+),([0-9]{2})",
                          texto)
    if not campos:
        return Revisao("Data, descrição ou valor ausente ou incerto")
    try:
        dia = datetime.strptime(campos[1], "%d/%m/%Y").date()
        centavos = int(campos[3]) * 100 + int(campos[4])
    except ValueError:
        return Revisao("Data ou valor inválido")
    if not 0 < centavos <= 2**63 - 1:
        return Revisao("Valor incerto")
    nome = " ".join(campos[2].split())
    if re.search(r"\b(estornos?|estornad[oa]s?|refund|reversal)\b", nome, re.I):
        return Revisao("Possível estorno")
    if nome in categorias:
        return Proposta(dia, centavos, nome, categorias[nome])
    # Não extrair substrings de texto livre nem usar nomes aprendidos no documento.
    seguros = [c for c in comerciais if c == nome and len(c) <= 80
               and re.fullmatch(r"[^\W\d_]+(?: [^\W\d_]+)*", c)]
    if len(seguros) != 1:
        return Revisao("Higienização incerta")
    if transporte is None:
        return Revisao("Categorização indisponível")
    corpo = json.dumps({"descricao": seguros[0]}, ensure_ascii=False,
                       separators=(",", ":")).encode()
    try:
        sugestao = transporte(corpo)
        if not isinstance(sugestao, str) or not re.fullmatch(r"[\w -]{1,60}", sugestao):
            raise ValueError
    except (HTTPException, OSError, ValueError, KeyError, TypeError):
        return Revisao("Categoria não validada")
    return Proposta(dia, centavos, nome, sugestao)
