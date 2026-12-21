"""Valida regras de revisão sem imprimir dados da fatura privada."""
import json
from nubank_previa import conferir
from ctypes import CDLL, c_char_p, c_int, c_void_p
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

lib = CDLL("libduktape.so.207")
lib.duk_create_heap.restype = c_void_p
ctx = lib.duk_create_heap(None, None, None, None, None)
if not ctx:
    raise MemoryError
lib.duk_get_global_string.argtypes = [c_void_p, c_char_p]
lib.duk_push_string.argtypes = [c_void_p, c_char_p]
lib.duk_pcall.argtypes = [c_void_p, c_int]
lib.duk_destroy_heap.argtypes = [c_void_p]
pdf = (ROOT/".privado/fatura.pdf").read_bytes()
dados = conferir(pdf)
assert len(dados["itens"]) == 14
assert len(dados["diferencas"]) == 1
_, soma, subtotal = dados["diferencas"][0]
assert abs(soma - subtotal) == 1
html = (ROOT/"tests/previa.html").read_text()
script = html.split("<script>")[1].split("const q=")[0]
assert dados["competencia"] == "2026-11"
assert len(dados["grupos"]) == len(dados["itens"])
script += "var dados=" + json.dumps(dados) + ";" + """
function ok(x){if(!x)throw Error("Regra de revisão");}
var linhas=dados.itens.map(function(item,i){
 return {id:i,v:item[2],tipo:sugestao(item[1],item[2]),cat:classificar(item[1]).cat,
  acao:'Automática',bloqueio:dados.grupos[i]===dados.diferencas[0][0]};
});
ok(macros.length===12&&macros.every(function(m,i){return macros.indexOf(m)===i;}));
ok(migrar('Supermercado')==='Alimentação'&&migrar('Serviços digitais')===macros[7]);
ok(classificar('','',null,'5411').cat==='Alimentação');
ok(classificar('','',null,'5912').cat==='Saúde');
ok(classificar('','',null,'0000').cat==='');
ok(classificar('','Antiga sem equivalente').cat==='');
ok(classificar('',macros[2],macros[3],'5411').cat===macros[2]);
ok(classificar('',null,macros[3],'5411').cat===macros[3]);
ok(classificar('IOF de serviço').cat===macros[9]);
ok(classificar('Parcelamento de fatura').cat==='');
ok(classificar('iFood').detalhe==='Delivery');
ok(classificar('iFood',null,null,'5912').cat==='');
ok(classificar('Amazon Web Services').cat===macros[7]);
ok(classificar('Amazon').cat===macros[6]);
ok(classificar('','Outros').cat==='Outros');
var despesas=linhas.filter(function(x){return x.tipo==='Despesa';});
var cobertura=despesas.filter(function(x){return x.cat;}).length;
var inicio=resumir(linhas);
ok(inicio.prontas.length>0 && inicio.prontas.length+inicio.pendentes===14);
ok(inicio.prontas.every(function(i){return !linhas[i].bloqueio&&linhas[i].cat;}));
ok(resumir(linhas).total===inicio.total);
var x=linhas[inicio.prontas[0]];
x.acao='Deixar de fora';
ok(resumir(linhas).total===inicio.total-x.v);
x.acao='Automática';x.duplicada=true;
ok(motivo(x));
x.acao='Conferida';ok(!motivo(x));
x.cat='';ok(motivo(x));
linhas.forEach(function(y){y.bloqueio=false});
var pagamentos=linhas.filter(function(y){return y.tipo==='Pagamento de fatura'});
ok(pagamentos.length===1&&resumir(linhas).pagamentos===-pagamentos[0].v);
ok(centavos("0,01")===1&&centavos("-1")===null);
function Option(text,value){this.value=value}
function dinheiro(v){return String(v)}
var seletor={dataset:{},parentElement:{},replaceChildren:function(){this.value='';this.ids=[]},
 add:function(o){this.ids.push(o.value)}};
var linha={tipo:'Despesa',cat:macros[0],v:10100,parcelas:[{mes:'2026-11',id:'a',valor:10000},
 {mes:'2026-12',id:'b',valor:10000}]};
selecionarParcela(linha,seletor,'2026-11');
ok(motivo(linha)&&seletor.ids.join()==='a');
seletor.value='a';
selecionarParcela(linha,seletor,'2026-11');
ok(!motivo(linha)&&linha.parcela==='a');
selecionarParcela(linha,seletor,'2026-12');
ok(motivo(linha)&&!linha.parcela&&seletor.ids.join()==='b');
linha.tipo='Transferência';
selecionarParcela(linha,seletor,'2026-12');
ok(!motivo(linha)&&seletor.parentElement.hidden);
JSON.stringify({prontas:inicio.prontas.length,pendentes:inicio.pendentes,despesas:despesas.length,categorizadas:cobertura});
"""
lib.duk_safe_to_lstring.argtypes = [c_void_p, c_int, c_void_p]
lib.duk_safe_to_lstring.restype = c_char_p
try:
    lib.duk_get_global_string(ctx, b"eval")
    lib.duk_push_string(ctx, script.encode())
    if lib.duk_pcall(ctx, 1):
        raise RuntimeError(lib.duk_safe_to_lstring(ctx, -1, None).decode())
    print("Primeira leitura:", lib.duk_safe_to_lstring(ctx, -1, None).decode())
finally:
    lib.duk_destroy_heap(ctx)
