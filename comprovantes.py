"""Leitura local de comprovantes Pix. Somente campos financeiros saem do leitor."""
from hashlib import sha256
from datetime import date
from io import BytesIO
import re

from arquivos import ArquivoIncompativel, dinheiro, hash_campos
from avulsa import normalizar
from documentos import extrair
from importacao import Formato
from revisao import Linha

MESES = 'jan fev mar abr mai jun jul ago set out nov dez'.split()
TIPOS = ('pagamento', 'recebimento')


def interpretar_pix(texto, tipo):
    linhas = [s.strip() for s in texto.splitlines() if s.strip()]
    texto = "\n".join(linhas)
    base = normalizar(texto)
    if (tipo not in TIPOS or 'comprovante' not in base.split() or
            'pix' not in base.split() or re.search(r'\b(agendamento|agendad[oa]|cancelad[oa]|pendente|devolucao|estorno|falhou|recusad[oa])\b', base)):
        raise ValueError
    datas = set()
    for d, m, a in re.findall(r'(?im)^(\d{2})(?:/| )([a-z]{3}|\d{2})(?:/| )(\d{4})\b', texto):
        datas.add(date(int(a), int(m) if m.isdigit() else MESES.index(m.lower())+1, int(d)))
    dia, = datas
    valor, = re.findall(r'(?im)^valor(?: pago| recebido)?\s+R\$\s*([\d.]+,\d{2})\s*$', texto)
    centavos = dinheiro(valor)
    if not centavos:
        raise ValueError
    nomes = [normalizar(s) for s in linhas]
    def pessoa(rotulo):
        if nomes.count(rotulo) == 1:
            return nomes[nomes.index(rotulo)+1]
    mesmo = pessoa('de') and pessoa('de') == pessoa('para')
    natureza = 'transferencia' if mesmo else 'despesa' if tipo == 'pagamento' else 'receita'
    return dia, centavos, natureza


def comprovante(raw, tipo, origem):
    if not normalizar(origem):
        raise ArquivoIncompativel("Informe o apelido da conta.")
    try:
        if raw.startswith(b'%PDF-'):
            from pypdf import PdfReader
            pdf = PdfReader(BytesIO(raw))
            if not 1 <= len(pdf.pages) <= 2:
                raise ValueError
            texto = '\n'.join(p.extract_text() for p in pdf.pages)
        else:
            texto = '\n'.join(s for s, _ in extrair('foto', raw))
        dia, n, natureza = interpretar_pix(texto, tipo)
    except Exception:
        raise ArquivoIncompativel('Não foi possível identificar um único Pix concluído com data e valor. Confira o comprovante.') from None
    conta = hash_campos('extrato', normalizar(origem))
    arquivo = sha256(raw).hexdigest()
    nome = {'transferencia':'Pix entre contas próprias', 'despesa':'Pix enviado', 'receita':'Pix recebido'}[natureza]
    valor = ('-' if tipo == 'pagamento' else '') + f'{n//100}.{n%100:02}'
    campos = dict(descricao=nome, natureza=natureza, valor=valor, colunas='sugeridas')
    return Formato.CSV_EXTRATO, [Linha('doc:'+hash_campos(conta, arquivo), campos, dia,
                                      dia.isoformat()[:7], conta, arquivo)]
