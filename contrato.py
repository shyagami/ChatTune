"""Contrato de transporte compartilhado com o navegador."""
import json
from datetime import date
from pathlib import Path
from catalogo import Componente

TIPOS = json.loads(Path(__file__).with_name("contrato.json").read_text())


def valido(tipo, v):
    if isinstance(tipo, list):
        return v in tipo
    if tipo.startswith("*"):
        return type(v) is list and all(valido(tipo[1:], item) for item in v)
    if tipo == "inteiro":
        return type(v) is int and 0 <= v <= 2**53 - 1
    if tipo == "booleano":
        return type(v) is bool
    if tipo == "texto":
        return type(v) is str and bool(v.strip())
    if tipo in ("data", "mes"):
        if type(v) is not str:
            return False
        s = v + ("-01" if tipo == "mes" else "")
        try:
            return date.fromisoformat(s).isoformat() == s
        except ValueError:
            return False
    if tipo == "componente":
        return (type(v) is dict and set(v) == {"nome", "props"}
                and v["nome"] in tuple(c.value for c in Componente)
                and valido(v["nome"], v["props"]))
    campos = TIPOS[tipo]
    if isinstance(campos, list):
        return v in campos
    if type(v) is not dict or v.keys() - {k.rstrip("?") for k in campos}:
        return False
    for nome, subtipo in campos.items():
        chave = nome.rstrip("?")
        if chave not in v and nome.endswith("?"):
            continue
        if not valido(subtipo, v.get(chave)):
            return False
    if tipo == "BatchReviewDrawer":
        return len({r["linhaId"] for r in v["linhas"]}) == len(v["linhas"])
    return True


def evento(tipo, dados):
    if tipo not in ("processing_status", "linha", "componente", "fim", "erro") or not valido(tipo, dados):
        raise ValueError("Evento inválido")
    return f"event: {tipo}\ndata: {json.dumps(dados, separators=(',', ':'))}\n\n".encode()


def diretiva(componente, **props):
    dados = dict(nome=componente.value, props=props)
    if not valido("componente", dados):
        raise ValueError("Propriedades inválidas")
    return dados
