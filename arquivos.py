"""Leitura local de extratos e faturas. Não registra movimentos financeiros."""
import csv
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256
from io import BytesIO, StringIO
import json
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile, is_zipfile

from avulsa import normalizar
from encargos import classificar
from importacao import Formato
from interpretador import sugerir_colunas, interpretar_json, validar_json
from revisao import Linha

LIMITE = 12 * 1024**2


class ArquivoIncompativel(ValueError):
    pass


@dataclass(frozen=True)
class Movimento:
    dia: date
    nome: str
    valor: int
    identidade: str = ""
    natureza: str = ""
    sugerida: bool = False


def texto(raw):
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252")


def dinheiro(s, decimal=None):
    s = s.strip().replace("−", "-").replace("\xa0", " ")
    m = re.fullmatch(r"([+-]?)\s*(?:R\$\s*)?([0-9.,]+)", s)
    if not m:
        raise ArquivoIncompativel("Confira o formato dos valores.")
    n = m[2]
    if decimal is None:
        decimal = "," if "," in n else "."
    if decimal == "," and re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{3})+,[0-9]{2}", n):
        n = n.replace(".", "")
    inteiro, _, fracao = n.partition(decimal)
    if not inteiro.isdigit() or len(inteiro) > 15 or (decimal in n and not re.fullmatch("[0-9]{1,2}", fracao)):
        raise ArquivoIncompativel("Valor ambíguo ou sem precisão de centavos.")
    return int(inteiro + fracao.ljust(2, "0")) * (-1 if m[1] == "-" else 1)


def data(s):
    s = s.strip()
    if "/" in s:
        return datetime.strptime(s, "%d/%m/%Y").date()
    return date.fromisoformat(s)


def tabela(linhas):
    sugerida = False
    for linha in linhas:
        titulos = [normalizar(v) for v in linha]
        def coluna(*opcoes):
            indices = [i for i, v in enumerate(titulos) if v in opcoes]
            if len(indices) == 1:
                return indices[0]
        d = coluna("date", "data", "data lancamento", "data da compra")
        n = coluna("title", "descricao", "historico", "lancamento", "estabelecimento")
        v = coluna("amount", "valor", "valor r", "valor brl")
        if None not in (d, n, v):
            break
        mapeamento = sugerir_colunas(titulos)
        if mapeamento:
            d, n, v = mapeamento
            sugerida = True
            break
    else:
        raise ArquivoIncompativel("Cabeçalho sem data, descrição e valor identificáveis.")
    for linha in linhas:
        if not any(x.strip() for x in linha):
            continue
        if len(linha) != len(titulos):
            raise ArquivoIncompativel("Colunas inconsistentes. Confira o separador.")
        nome = linha[n].strip()
        if normalizar(nome) in ("saldo", "saldo anterior", "saldo do dia", "saldo final", "saldo inicial"):
            continue
        yield Movimento(data(linha[d]), nome, dinheiro(linha[v]), sugerida=sugerida)


def xml(raw):
    if b"<!" in raw.upper() or b"\x00" in raw:
        raise ArquivoIncompativel("XML não suportado.")
    return ET.fromstring(raw)


def planilha(z):
    strings = []
    if "xl/sharedStrings.xml" in z.namelist():
        strings = ["".join(s.itertext()) for s in xml(z.read("xl/sharedStrings.xml"))]
    if len([n for n in z.namelist() if re.fullmatch("xl/worksheets/sheet[0-9]+.xml", n)]) != 1:
        raise ArquivoIncompativel("Exporte uma única aba de movimentações.")
    for row in xml(z.read("xl/worksheets/sheet1.xml")).iterfind(".//{*}row"):
        valores = []
        for c in row.findall("{*}c"):
            if c.find("{*}f") is not None:
                raise ArquivoIncompativel("Exporte valores em vez de fórmulas.")
            col = re.fullmatch(r"([A-Z])[0-9]+", c.get("r", ""))
            if not col:
                raise ArquivoIncompativel("Coluna de planilha não suportada.")
            while len(valores) < ord(col[1]) - 64:
                valores.append("")
            valor = c.findtext("{*}v") or ""
            if c.get("t") == "s":
                valor = strings[int(valor)]
            elif c.get("t") == "inlineStr":
                valor = "".join(c.itertext())
            valores[-1] = valor
        yield valores


def ofx(raw, cartao):
    s = texto(raw)
    inicio = re.search(r"<OFX\s*>", s, re.I)
    if not inicio or "<!" in s.upper():
        raise ArquivoIncompativel("Estrutura OFX inválida.")
    s = s[inicio.start():]
    if len(re.findall(r"<(?:CC)?STMTRS>", s, re.I)) != 1:
        raise ArquivoIncompativel("Use uma conta ou cartão por arquivo OFX.")
    if bool(re.search("<CCSTMTRS>", s, re.I)) != cartao:
        raise ArquivoIncompativel("Confira a escolha entre fatura e extrato.")
    if re.findall(r"<CURDEF>\s*([^<\s]+)", s, re.I) != ["BRL"]:
        raise ArquivoIncompativel("A moeda precisa ser BRL.")
    blocos = re.findall(r"<STMTTRN>(.*?)</STMTTRN>", s, re.I | re.S)
    if len(blocos) != len(re.findall("<STMTTRN>", s, re.I)):
        raise ArquivoIncompativel("OFX incompleto.")
    for bloco in blocos:
        # OFX 1.x permite campos sem tag de fechamento; 2.x usa XML.
        campos = {}
        for tag, conteudo in re.findall(r"<([a-zA-Z0-9]+)>([^<\r\n]*)", bloco):
            tag = tag.upper()
            if tag in campos:
                raise ArquivoIncompativel("Campo OFX repetido.")
            campos[tag] = conteudo.strip().replace("&amp;", "&")
        valor = dinheiro(campos["TRNAMT"], ".")
        tipo = campos["TRNTYPE"].upper()
        natureza = {"DEBIT":"despesa", "CREDIT":"receita", "FEE":"tarifa",
                    "XFER":"transferencia"}.get(tipo, "revisar")
        if cartao and tipo == "CREDIT":
            natureza = "revisar"
        yield Movimento(datetime.strptime(campos["DTPOSTED"][:8], "%Y%m%d").date(),
                        campos.get("MEMO") or campos.get("NAME", ""), -valor if cartao else valor,
                        campos.get("FITID", ""), natureza)


def pdf(raw, cartao, mes, resumo=None):
    if cartao:
        from fatura_nubank import conferir
        fat = conferir(raw)
        if fat["competencia"] != mes:
            raise ArquivoIncompativel("Confira a competência indicada no PDF.")
        if resumo is not None:
            resumo.update(anteriorCentavos=fat["anterior"], totalPagarCentavos=fat["pagar"])
        meses = "JAN FEV MAR ABR MAI JUN JUL AGO SET OUT NOV DEZ".split()
        for (d, nome, valor), grupo in zip(fat["itens"], fat["grupos"]):
            dia, sigla = d.split()
            m = meses.index(sigla)+1
            ano = int(mes[:4]) - (m > int(mes[-2:]))
            pendente = grupo != "Compras" or any(g == grupo for g, *_ in fat["diferencas"])
            yield Movimento(date(ano,m,int(dia)), nome, valor, natureza="revisar" if pendente else "")
        return
    from pypdf import PdfReader
    documento = PdfReader(BytesIO(raw))
    if documento.is_encrypted or len(documento.pages) > 100:
        raise ArquivoIncompativel("Use um PDF legível e sem senha.")
    for pagina in documento.pages:
        linhas = [l.strip() for l in pagina.extract_text(extraction_mode="layout").splitlines() if l.strip()]
        for i, linha in enumerate(linhas):
            if not re.fullmatch(r"\d{2}/\d{2}/\d{4}", linha):
                continue
            item = re.fullmatch(r"(.+?)\s{2,}([−+-]?\s*R\$\s*[\d.]+,\d\d)", linhas[i-1]) if i else None
            if not item:
                raise ArquivoIncompativel("Confira o layout das movimentações do PDF.")
            yield Movimento(data(linha), item[1].strip(), dinheiro(item[2], ","))


def movimentos(raw, cartao, mes, *, compactado=False, resumo=None):
    if not 0 < len(raw) <= LIMITE:
        raise ArquivoIncompativel("Arquivo vazio ou maior que 12 MB.")
    if raw.startswith(b"%PDF"):
        try:
            return list(pdf(raw, cartao, mes, resumo))
        except ModuleNotFoundError as erro:
            raise ArquivoIncompativel("Leitor PDF indisponível no servidor.") from erro
        except ArquivoIncompativel:
            raise
        except Exception as erro:
            raise ArquivoIncompativel("Não foi possível conferir este PDF. Verifique o tipo ou use CSV ou OFX.") from erro
    if raw.startswith(b"PK") and is_zipfile(BytesIO(raw)):
        with ZipFile(BytesIO(raw)) as z:
            itens = [i for i in z.infolist() if not i.is_dir()]
            if any(i.flag_bits & 1 for i in itens):
                raise ArquivoIncompativel("ZIP protegido. Envie o arquivo extraído, sem senha.")
            if len(itens)>200 or sum(i.file_size for i in itens)>LIMITE:
                raise ArquivoIncompativel("Arquivo descompactado excede os limites.")
            if "xl/workbook.xml" in z.namelist():
                return list(tabela(planilha(z)))
            if compactado or len(itens)!=1:
                raise ArquivoIncompativel("Envie um documento por vez.")
            return movimentos(z.read(itens[0]), cartao, mes, compactado=True, resumo=resumo)
    if b"<OFX>" in raw[:4096].replace(b"\0", b"").upper():
        return list(ofx(raw, cartao))
    s = texto(raw)
    s = s.lstrip("\n\r")
    if not s:
        raise ArquivoIncompativel("Arquivo vazio.")
    cabecalho = s.splitlines()[0]
    separador = max((",", ";", "\t"), key=cabecalho.count)
    return list(tabela(csv.reader(StringIO(s), delimiter=separador, strict=True)))


def hash_campos(*valores):
    return sha256(json.dumps(valores, default=str).encode()).hexdigest()


def parcela_explicita(descricao):
    parcelas = re.findall(r"\bparcela\s+(\d{1,3})\s*(?:/|de)\s*(\d{1,3})\b", descricao, re.I)
    if len(parcelas) == 1:
        posicao, quantidade = map(int, parcelas[0])
        if 1 <= posicao <= quantidade:
            return dict(posicao=posicao, quantidade=quantidade)
    return None


def documento(raw, tipo, origem, mes="", *, mapa=None):
    cartao = tipo == "fatura"
    if tipo not in ("fatura", "extrato") or not normalizar(origem):
        raise ArquivoIncompativel("Indique a origem e o tipo do documento.")
    if cartao and not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", mes):
        raise ArquivoIncompativel("Informe a competência da fatura.")
    try:
        resumo = {}
        if mapa is None:
            itens = movimentos(raw, cartao, mes, resumo=resumo)
        else:
            from layout_local import ler_layout
            itens = ler_layout(raw, mapa)
    except ArquivoIncompativel:
        raise
    except (ValueError, IndexError, KeyError, csv.Error, ET.ParseError) as erro:
        raise ArquivoIncompativel("Confira o formato, as datas e as colunas do documento.") from erro
    if not itens or len(itens)>5000:
        raise ArquivoIncompativel("Nenhuma movimentação reconhecida ou lote muito grande.")
    ids = Counter(i.identidade for i in itens)
    conta = hash_campos(tipo, normalizar(origem))
    arquivo = sha256(raw).hexdigest()
    contexto = dict(versao="1.0", tipo=tipo, moeda="BRL", contaId=conta, arquivoId=arquivo,
                    resumoFatura=resumo or None)
    registros = []
    for pos, item in enumerate(itens):
        identidade = (item.identidade,) if item.identidade and ids[item.identidade]==1 else (arquivo,pos)
        registros.append(dict(
            ordem=pos+1, id=hash_campos(conta, *identidade), data=item.dia.isoformat(),
            competencia=mes if cartao else item.dia.isoformat()[:7], descricao=item.nome,
            valorCentavos=-item.valor if cartao else item.valor,
            naturezaOrigem=item.natureza or None, parcela=parcela_explicita(item.nome),
            extracao="llm_local" if mapa is not None else "colunas_sugeridas" if item.sugerida else "leitor"))
    try:
        resposta = interpretar_json(json.dumps(dict(contexto, movimentos=registros), ensure_ascii=False))
        return validar_json(resposta, contexto, registros)
    except (ValueError, TypeError, RecursionError) as erro:
        raise ArquivoIncompativel("O JSON diverge do documento. Revise a importação.") from erro


def importar(raw, tipo, origem, mes="", *, mapa=None):
    doc = documento(raw, tipo, origem, mes, mapa=mapa)
    cartao = doc["tipo"] == "fatura"
    linhas = []
    for item in doc["movimentos"]:
        nome = item["descricao"]
        centavos = item["valorCentavos"] * (-1 if cartao else 1)
        v = abs(centavos)
        valor = ("-" if centavos<0 else "") + f"{v//100}.{v%100:02}"
        campos = dict(valor=valor, descricao=nome, natureza=item["naturezaOrigem"] or "")
        if not normalizar(nome) or re.search(r"\b(?:pagamento de fatura|transferência|transferencia|pix entre contas)\b", nome, re.I):
            campos["natureza"] = "revisar"
        if not cartao and centavos > 0 and "emprestimo" in normalizar(nome).split():
            campos["natureza"] = "revisar"
            campos["sugestao"] = "emprestimo"
        sugestao = item["naturezaSugerida"]
        if sugestao:
            campos["sugestao"] = sugestao
            esperada = campos["natureza"] or ("despesa" if item["valorCentavos"] < 0 else "receita")
            if sugestao != esperada:
                campos["natureza"] = "revisar"
        classificar(campos, credito=item["valorCentavos"] > 0, cartao=cartao)
        if item["extracao"] in ("llm_local", "colunas_sugeridas"):
            campos["colunas"] = "sugeridas"
        linhas.append(Linha("doc:"+item["id"], campos, date.fromisoformat(item["data"]),
                            item["competencia"], doc["contaId"], doc["arquivoId"]))
    return (Formato.CSV_FATURA if cartao else Formato.CSV_EXTRATO), linhas
