"""Prévia de conferência do layout Nubank observado. Sem gravação financeira."""
import re
from io import BytesIO
from pypdf import PdfReader

VALOR = re.compile(r"([−-]?)R\$ ([\d.]+),(\d{2})$")
DATA = re.compile(r"^(\d{2} (?:JAN|FEV|MAR|ABR|MAI|JUN|JUL|AGO|SET|OUT|NOV|DEZ))\b")


def valor(texto):
    sinal, reais, centavos = VALOR.search(texto).groups()
    return (-1 if sinal else 1) * int(reais.replace(".", "") + centavos)


def conferir(pdf):
    paginas = [p.extract_text().splitlines() for p in PdfReader(BytesIO(pdf)).pages]
    resumo, = [p for p in paginas if "RESUMO DA FATURA ATUAL" in p]
    def total(nome):
        linha, = [l for l in resumo if l.startswith(nome)]
        return valor(linha)
    linhas = []
    for pagina in paginas:
        if not any(l.startswith("TRANSAÇÕES DE ") for l in pagina):
            continue
        if not any(DATA.match(l) for l in pagina[3:]):
            continue
        for l in pagina[3:]:
            if re.fullmatch(r"\d+ de \d+", l):
                break
            linhas.append(l.strip())
    corte, = [i for i,l in enumerate(linhas) if l.startswith("Pagamentos e Financiamentos")]
    meses = "JAN FEV MAR ABR MAI JUN JUL AGO SET OUT NOV DEZ".split()
    referencias = set(re.findall(r"^FATURA \d{2} ([A-Z]{3}) (\d{4})\b", "\n".join(resumo), re.M))
    competencia = None
    if len(referencias) == 1:
        mes, ano = referencias.pop()
        if mes in meses:
            competencia = f"{ano}-{meses.index(mes)+1:02}"
    itens, diferencas, grupos = [], [], []
    for grupo in (linhas[:corte], linhas[corte:]):
        secao = "Pagamentos e Financiamentos" if grupo[0].startswith("Pagamentos") else "Compras"
        indices = [i for i,l in enumerate(grupo) if DATA.match(l)]
        if not indices or indices[0] != 1:
            raise ValueError("Seção inesperada")
        subtotal = 0
        for inicio, fim in zip(indices, indices[1:]+[len(grupo)]):
            bloco = grupo[inicio:fim]
            data = DATA.match(bloco[0])[1]
            quantia = valor(bloco[-1])
            descricao = VALOR.sub("", bloco[0][len(data):].strip())
            if not descricao:
                descricao = VALOR.sub("", bloco[1])
            descricao = re.sub(r"^•+\s*\d+\s*", "", descricao).strip()
            if not descricao:
                raise ValueError("Descrição ausente")
            itens.append([data, descricao, quantia])
            grupos.append(secao)
            subtotal += quantia
        if subtotal != valor(grupo[0]):
            diferencas.append([secao, subtotal, valor(grupo[0])])
    anterior = total("Fatura anterior")
    pagar = total("Total a pagar")
    if anterior + sum(item[2] for item in itens) != pagar:
        raise ValueError("Total divergente")
    return dict(itens=itens, grupos=grupos, competencia=competencia, diferencas=diferencas, anterior=anterior, pagar=pagar)
