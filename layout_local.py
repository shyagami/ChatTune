"""Conferência independente de sugestões de layout para documentos tabulares."""
import csv
from io import BytesIO, StringIO
import re
from zipfile import ZipFile

from avulsa import normalizar
from llm_local import LayoutInseguro, perguntar, validar_mapa


def _linhas(raw):
    from arquivos import LIMITE, texto, planilha
    if not 0 < len(raw) <= LIMITE:
        raise LayoutInseguro("Tamanho inválido.")
    if raw.startswith(b"%PDF"):
        from pypdf import PdfReader
        pdf = PdfReader(BytesIO(raw))
        if pdf.is_encrypted or not 1 <= len(pdf.pages) <= 50:
            raise LayoutInseguro("PDF indisponível ou muito grande.")
        for pagina in pdf.pages:
            bloco = pagina.extract_text(extraction_mode="layout")
            if not bloco.strip() or "RESUMO DA FATURA ATUAL" in bloco:
                raise LayoutInseguro("Use o leitor original ou um PDF com tabela de texto.")
            for linha in bloco.splitlines():
                if linha.strip():
                    yield re.split(r"\s{2,}", linha.strip())
    elif raw.startswith(b"PK"):
        with ZipFile(BytesIO(raw)) as z:
            if (len(z.infolist()) > 200 or sum(x.file_size for x in z.infolist()) > LIMITE
                    or any(x.flag_bits & 1 for x in z.infolist()) or "xl/workbook.xml" not in z.namelist()):
                raise LayoutInseguro("Use uma planilha XLSX sem senha.")
            yield from planilha(z)
    else:
        s = texto(raw).strip()
        if not s or "<OFX>" in s[:4096].upper():
            raise LayoutInseguro("Use o leitor normal para OFX.")
        separador = max((";", ",", "\t"), key=s.splitlines()[0].count)
        yield from csv.reader(StringIO(s), delimiter=separador, strict=True)


def _tipo(celula):
    from arquivos import data, dinheiro
    if re.fullmatch(r"(?:\d{4}-\d\d-\d\d|\d{1,2}/\d{1,2}/\d{4})", celula):
        try:
            data(celula)
            return "data"
        except ValueError:
            return None
    try:
        dinheiro(celula)
        return "valor"
    except ValueError:
        if any(c.isalpha() for c in celula):
            return "descricao"
    return None


def examinar(raw):
    linhas = []
    for linha in _linhas(raw):
        if not any(v.strip() for v in linha):
            continue
        if len(linhas) > 5000 or len(linha)>24:
            raise LayoutInseguro("Tabela muito grande.")
        linhas.append([v.strip() for v in linha])
    if len(linhas)<2:
        raise LayoutInseguro("Falta a tabela.")
    cabecalho, *dados = linhas
    titulos = [normalizar(c) for c in cabecalho]
    if (not 3 <= len(titulos) <= 24 or len(set(titulos)) != len(titulos)
            or any(not re.fullmatch(r"[^\W\d_]+(?: [^\W\d_]+){0,7}", t) or len(t)>64 for t in titulos)
            or any(len(l)!=len(titulos) for l in dados)):
        raise LayoutInseguro("É necessário um cabeçalho único e linhas completas.")
    colunas = []
    for i,titulo in enumerate(titulos):
        tipos = {_tipo(l[i]) for l in dados[:32]}
        bloquear = bool(set(titulo.split()) & {
            "saldo","balance","moeda","currency","limite","limit","cpf","cnpj","agencia","conta","account",
            "vencimento","due","identificador","id","numero","documento","senha","password"})
        colunas.append(dict(titulo=titulo, tipos=[tipos.pop()] if len(tipos)==1 and None not in tipos else [],
                            bloqueada=bloquear))
    return colunas, dados


def sugerir_layout(raw):
    colunas, _ = examinar(raw)
    return perguntar(colunas)


def ler_layout(raw, mapa):
    from arquivos import Movimento, data, dinheiro
    colunas, linhas = examinar(raw)
    dia, nome, valor = validar_mapa(mapa, colunas)
    itens = []
    for linha in linhas:
        if (_tipo(linha[dia]) != "data" or _tipo(linha[nome]) != "descricao"
                or _tipo(linha[valor]) != "valor"
                or normalizar(linha[nome]).startswith(("saldo", "balance", "total "))):
            raise LayoutInseguro("Linha ambígua. Confira o documento.")
        itens.append(Movimento(data(linha[dia]), linha[nome], dinheiro(linha[valor]), sugerida=True))
    return itens
