"""Prévia de encargos da CTUNE-14. Sem gravação no livro ou envio externo."""
from dataclasses import dataclass
import re
from avulsa import normalizar


@dataclass(frozen=True)
class Indicio:
    tipos: tuple[str, ...]
    sentido: str
    revisar: bool


def identificar(descricao, *, credito, tarifa_bancaria=False):
    """Somente para uma transação efetiva, após normalizar o sinal do emissor."""
    texto = normalizar(descricao)
    tipos = []
    if re.search(r"\b(iof|imposto|tributo|irrf)\b", texto):
        tipos.append("imposto")
    if tarifa_bancaria or re.search(r"\b(tarifa|tarifas|anuidade)\b", texto):
        tipos.append("tarifa")
    if re.search(r"\bjuros\b", texto):
        tipos.append("juros")
    if re.search(r"\bmultas?\b", texto):
        tipos.append("multa")
    if not tipos:
        return None
    devolucao = bool(re.search(r"\b(estorno|restituicao|devolucao|reembolso)\b", texto))
    incerto = bool(re.search(r"\b(sem|isento|isenta|simulacao|previsao|taxa|limite de juros|parcelamento|incluindo|incluso|embutido|com juros)\b", texto))
    revisar = len(tipos) != 1 or credito != devolucao or incerto
    return Indicio(tuple(tipos), "revisar" if revisar else "restituicao" if credito else "cobranca", revisar)


def diferenca_transferencia(saida, entrada):
    """Uma diferença positiva é só uma hipótese de tarifa."""
    if any(type(n) is not int or n <= 0 for n in (saida, entrada)):
        raise ValueError("Informe valores positivos em centavos.")
    return saida - entrada


def conferir_composicao(total, principal, *, imposto=0, tarifa=0, juros=0, multa=0):
    """Comparar componentes mutuamente exclusivos do mesmo período e operação."""
    partes = (principal, imposto, tarifa, juros, multa)
    if any(type(n) is not int or n < 0 for n in (total, *partes)):
        raise ValueError("Informe magnitudes inteiras em centavos.")
    return total - sum(partes)


CATEGORIAS = {"imposto": "Impostos", "tarifa": "Tarifas", "juros": "Juros", "multa": "Multas"}


def classificar(campos, *, credito, cartao):
    """Aplicar somente à linha monetária, nunca ao texto explicativo da fatura."""
    nome = campos["descricao"]
    indicio = identificar(nome, credito=credito, tarifa_bancaria=campos["natureza"] == "tarifa")
    if not indicio:
        return
    if (indicio.revisar or campos["natureza"] == "revisar" or
            (credito and (cartao or "estorno" in normalizar(nome).split()))):
        campos["natureza"] = "revisar"
        campos["alerta"] = "Confira se há encargo separado ou apenas informação contratual."
        return
    tipo, = indicio.tipos
    campos["encargo"] = tipo
    if credito:
        campos["natureza"] = "receita"
        campos["restituicao"] = True
    else:
        campos["natureza"] = "tarifa" if tipo == "tarifa" else "despesa"


def recalcular(regra):
    """Prévia de atraso. Pagamentos abatem apenas principal ao fim do dia."""
    from datetime import date
    from fractions import Fraction

    def campo(nome):
        valor = regra.get(nome)
        if valor is None or valor == "":
            raise ValueError(f"Informe o campo {nome}.")
        return valor

    def inteiro(valor, nome):
        if type(valor) is not int or not 0 <= valor <= 10**14:
            raise ValueError(f"Confira {nome}. Use um inteiro não negativo.")
        return valor

    def dia(valor):
        try:
            return date.fromisoformat(valor)
        except (TypeError, ValueError):
            raise ValueError("Confira as datas do contrato.") from None

    if not isinstance(regra, dict):
        raise ValueError("Informe as condições contratuais.")
    versao = campo("versao")
    tipo = campo("tipo")
    regime = campo("regime")
    modo = campo("arredondamento")
    if not isinstance(versao, str) or not versao.strip() or tipo not in CATEGORIAS:
        raise ValueError("Confira a versão e o tipo de encargo.")
    if modo not in ("meio_acima", "meio_par", "truncar"):
        raise ValueError("Confira o arredondamento final.")
    base = inteiro(campo("base"), "a base")
    vencimento, fim = dia(campo("vencimento")), dia(campo("ate"))
    inicio = vencimento.toordinal() + inteiro(campo("carencia"), "a carência")
    pagamentos = campo("pagamentos")
    if not base or not isinstance(pagamentos, list):
        raise ValueError("Confira a base positiva e a lista de pagamentos.")
    saldo = base
    anterior = vencimento.toordinal()
    trechos = []
    for p in pagamentos:
        if not isinstance(p, dict):
            raise ValueError("Confira os pagamentos.")
        data = dia(p.get("data")).toordinal()
        valor = inteiro(p.get("valor"), "o pagamento")
        if not anterior <= data <= fim.toordinal() or not 0 < valor <= saldo:
            raise ValueError("Confira a ordem, as datas e os valores pagos.")
        trechos.append((saldo, max(0, data - max(inicio, anterior))))
        saldo -= valor
        anterior = data
    trechos.append((saldo, max(0, fim.toordinal() - max(inicio, anterior))))
    dias = sum(n for saldo, n in trechos if saldo)
    total = Fraction(0)
    if regime == "fixo":
        if regra.get("taxa") or regra.get("periodo"):
            raise ValueError("Valor fixo não admite taxa ou período.")
        fixo = inteiro(campo("fixo"), "o valor fixo")
        if dias:
            total = Fraction(fixo)
    else:
        taxa = campo("taxa")
        if not isinstance(taxa, str) or not re.fullmatch(r"[0-9]{1,4}([.,][0-9]{1,12})?", taxa):
            raise ValueError("Use um percentual com até 12 casas decimais.")
        taxa = Fraction(taxa.replace(",", ".")) / 100
        if regime not in ("unico", "simples", "composto") or regra.get("fixo") is not None:
            raise ValueError("Confira o regime percentual.")
        if regime == "unico" and regra.get("periodo"):
            raise ValueError("Percentual único não admite período.")
        if regime != "unico":
            periodo = inteiro(campo("periodo"), "o período")
            if not periodo:
                raise ValueError("Informe um período positivo em dias.")
        for saldo, n in trechos:
            if not saldo or not n:
                continue
            if regime == "unico":
                total = saldo * taxa
                break
            if regime == "simples":
                total += saldo * taxa * n / periodo
            else:
                ciclos, resto = divmod(n, periodo)
                if resto or dias > 36600:
                    raise ValueError("Use períodos compostos completos e até 36.600 dias.")
                total += (saldo + total) * ((1 + taxa) ** ciclos - 1)
                if total > 10**14:
                    raise ValueError("O resultado excede o limite da prévia.")
    estimativa, resto = divmod(total.numerator, total.denominator)
    dobro = 2 * resto
    if modo != "truncar" and (dobro > total.denominator or
            (dobro == total.denominator and (modo == "meio_acima" or estimativa % 2))):
        estimativa += 1
    if estimativa > 10**14:
        raise ValueError("O resultado excede o limite da prévia.")
    cobrado = regra.get("cobrado")
    diferenca = None if cobrado is None else inteiro(cobrado, "o valor cobrado") - estimativa
    return dict(versao=versao, tipo=tipo, dias=dias, estimativa=estimativa,
                cobrado=cobrado, diferenca=diferenca)
