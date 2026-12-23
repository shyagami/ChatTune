"""Testa cliente.js com DOM e transporte simulados em Duktape."""
from ctypes import CDLL, c_char_p, c_int, c_void_p
from pathlib import Path
import json
import sys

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
capturas = json.load(sys.stdin) if "--capturas" in sys.argv else []
script = "var capturas=" + json.dumps(capturas) + ";\n" + (ROOT/"cliente.js").read_text() + "\niniciarTeste(" + (ROOT/"contrato.json").read_text() + r""");
function iniciarTeste(schema){
  var campos={}, pedidos=[], filhos=[];
  var documentMock={
    querySelector:function(k){return campos[k]||(campos[k]={
      setAttribute:function(k,v){this[k]=v;},
      appendChild:function(p){filhos.push(p);}
    });},
    createElement:function(){return {setAttribute:function(k,v){this[k]=v;},appendChild:function(o){filhos.push(o);}};}
  };
  document=documentMock;
  XMLHttpRequest=function(){
    this.open=function(m,url){this.metodo=m;this.url=url;};
    this.headers={};this.setRequestHeader=function(k,v){this.headers[k]=v;};
    this.getResponseHeader=function(){return "text/event-stream";};
    this.send=function(body){this.body=body;pedidos.push(this);};
  };
  function ok(v,msg){if(!v) throw Error(msg);}
  function resposta(s,status){
    var x=pedidos[pedidos.length-1];
    x.status=status||200;x.responseText=s;x.onloadend();
  }
  function evento(t,v){return "event: "+t+"\ndata: "+JSON.stringify(v)+"\n\n";}
  iniciar(schema);
  enviar("entrada","{}","a");
  ok(el("estado").textContent==="Preparando envio…","indicador");
  var card={nome:"TransactionConfirmCard",props:{interacaoId:"a",faltantes:["data"],sugestoes:{},possiveisDuplicados:[]}};
  resposta(evento("componente",card)+evento("fim",{}));
  function buscar(k,v){return filhos.filter(function(f){return f[k]===v;}).pop();}
  ok(buscar("name","data").type==="date","campo");
  buscar("textContent","Confirmar nova compra").onclick();
  ok(pedidos.length===1,"campos obrigatórios");
  buscar("textContent","Descartar revisão").onclick();
  ok(pedidos[1].url==="/decidir/a" && JSON.parse(pedidos[1].body).decisao==="fechar","fechar");
  resposta(JSON.stringify({estado:"encerrado",mensagem:"Revisão descartada."}));
  ok(el("painel").hidden,"descarte");
  card.props.faltantes=["outro"];
  ok(!valido("componente",card),"enum");
  crypto={randomUUID:function(){return "b";}};
  el("documento").value="fatura";
  el("origem").value="Meu cartão";
  el("competencia").value="2026-11";
  el("arquivo").files=["fatura.csv"];
  el("arquivo").value="fatura.csv";
  el("arquivo").onchange();
  ok(el("arquivo").value==="" && /Preparando/.test(el("estado").textContent),"upload");
  var h=pedidos[pedidos.length-1].headers;
  ok(h["X-Documento"]==="fatura" && h["X-Competencia"]==="2026-11" &&
     decodeURIComponent(h["X-Origem"])==="Meu cartão","origem do lote");
  var linha={linhaId:"1",resumo:"<teste>",estado:"pendente"};
  resposta(evento("linha",{loteId:"b",linha:linha})+evento("componente",{nome:"Outro",props:{}}));
  ok(filhos[filhos.length-1].textContent==="<teste>" && el("confirmar").disabled,"preservação");
  resposta("",503);
  ok(!el("tentar").hidden,"nova consulta");
  el("tentar").onclick();
  resposta(JSON.stringify({estado:"revisao",componente:{nome:"BatchReviewDrawer",props:{
    loteId:"b",quantidadeConfirmadas:39,linhas:[linha]}}}));
  filhos[filhos.length-1].onclick();
  ok(!el("confirmar").disabled,"excluir");
  filhos[filhos.length-1].onclick();
  ok(el("confirmar").disabled,"restaurar");
  enviar("entrada","","c");
  resposta("");
  resposta("",404);
  ok(/histórico/.test(el("estado").textContent),"incerto");
  ok(el("painel")["data-component"]==="BatchReviewDrawer","lote");
  ok(pedidos.map(function(x){return x.metodo;}).join()==="POST,POST,POST,GET,GET,POST,GET","reenvio");
  [
    ["SilentToast",{mensagem:"OK",referenciaDesfazer:"a"}],
    ["GuardrailGateModal",{codigo:"ZERO",mensagem:"Confira"}],
    ["MonthlyReportCard",{competencia:"2026-06",receitasCentavos:0,despesasCentavos:10000,
      divergencias:[{lancamentoId:"a",valorRegistradoCentavos:10000,valorCobradoCentavos:10100}]}]
  ].forEach(function(par){
    enviar(par[0]==="MonthlyReportCard"?"relatorio":"entrada","","d");
    resposta(evento("componente",{nome:par[0],props:par[1]})+evento("fim",{}));
    ok(el("painel")["data-component"]===par[0],par[0]);
    if(par[0]==="MonthlyReportCard"){
      var exibidos=filhos.map(function(no){return no.textContent;}).join("|");
      ok(exibidos.indexOf("Despesas|R$ 100,00")>=0,"total provisório");
      ok(exibidos.indexOf("Registrado · 06/2026|R$ 100,00|Em revisão|R$ 101,00")>=0,"divergência");
    }
  });
  card.props.faltantes=["data"];
  card.props.sugestoes={descricao:"Loja",valorCentavos:100,contaOuCartaoId:"pix-local"};
  card.props.possiveisDuplicados=[{descricao:"Loja",valorCentavos:100,data:"2026-06-24",lancamentoId:"ref"}];
  function abrirEntrada(){
    enviar("entrada","{}","a");
    resposta(evento("componente",card)+evento("fim",{}));
  }
  abrirEntrada();
  buscar("textContent","Mesma compra").onclick();
  var escolha=JSON.parse(pedidos[pedidos.length-1].body);
  ok(escolha.decisao==="mesma" && escolha.candidato==="ref","mesma compra");
  resposta(JSON.stringify({estado:"encerrado",mensagem:"Sem alteração."}));
  abrirEntrada();
  buscar("name","data").value="2026-06-24";
  var confirmar=buscar("textContent","Confirmar nova compra"), antes=pedidos.length;
  confirmar.onclick();confirmar.onclick();
  escolha=JSON.parse(pedidos[antes].body);
  ok(escolha.decisao==="nova" && escolha.correcoes.valorCentavos===100 && pedidos.length===antes+1,"nova compra");
  resposta(JSON.stringify({estado:"encerrado",mensagem:"Gravada."}));
  abrirEntrada();
  buscar("textContent","Consultar categoria e possíveis duplicidades").onclick();
  ok(JSON.parse(pedidos[pedidos.length-1].body).decisao==="consultar","consulta");
  card.props.categoriaRegra=card.props.sugestoes.categoriaId="Outros";
  card.props.versao=1;
  resposta(JSON.stringify({estado:"concluido",componente:card}));
  ok(buscar("name","categoriaId").value==="Outros" && buscar("name","regra").value==="manter","regra sugerida");
  ok(buscar("textContent","Desativar regra").value==="desativar","desativação");
  buscar("name","data").value="2026-06-24";
  buscar("name","categoriaId").value="Saúde";
  buscar("name","regra").value="atualizar";
  buscar("textContent","Confirmar nova compra").onclick();
  escolha=JSON.parse(pedidos[pedidos.length-1].body);
  ok(escolha.regra==="atualizar" && escolha.correcoes.categoriaId==="Saúde" && escolha.versao===1,"correção futura");
  resposta(JSON.stringify({estado:"encerrado",mensagem:"Gravada."}));
  el("textoPix").value="Padaria Sol | 45,90 | 24/06/2026 | Pix";
  el("rapida").onsubmit({preventDefault:function(){}});
  var pedidoPix=pedidos[pedidos.length-1];
  ok(JSON.parse(pedidoPix.body).texto.indexOf("Padaria Sol")===0,"texto explícito");
  resposta(evento("componente",{nome:"SilentToast",props:{mensagem:"Gravada",referenciaDesfazer:"ref"}})+evento("fim",{}));
  var desfazer=buscar("textContent","Desfazer"), n=pedidos.length;
  desfazer.onclick();desfazer.onclick();
  ok(pedidos.length===n+1 && pedidos[n].url==="/desfazer/b" && JSON.parse(pedidos[n].body).referenciaDesfazer==="ref","desfazer único");
  resposta(JSON.stringify({estado:"encerrado",mensagem:"Despesa desfeita."}));
  ok(el("painel").hidden && /desfeita/.test(el("estado").textContent),"retorno após desfazer");
  analisarLayout("arquivo","loteIA");
  ok(el("arquivo").disabled && pedidos[pedidos.length-1].url==="/layout","prévia local");
  resposta(JSON.stringify({data:2,descricao:1,valor:0}));
  var envioIA=pedidos[pedidos.length-1];
  ok(!el("arquivo").disabled && envioIA.url==="/lote/loteIA" &&
     JSON.parse(envioIA.headers["X-Layout"]).data===2,"mapa de colunas recebido");
  var loteIA={nome:"BatchReviewDrawer",props:{loteId:"loteIA",quantidadeConfirmadas:0,
    linhas:[{linhaId:"1",resumo:"Loja",estado:"resolvida"}],conferirColunas:true}};
  resposta(evento("componente",loteIA)+evento("fim",{}));
  ok(el("confirmar").disabled,"aguarda conferência das colunas");
  buscar("textContent","Conferi as colunas").onclick();
  ok(!el("confirmar").disabled,"confirmação após conferência");
  el("confirmar").onclick();
  ok(JSON.parse(pedidos[pedidos.length-1].body).conferiuColunas===true,"conferência enviada");
  enviar("lote","","central");
  var centralTeste={nome:"BatchReviewDrawer",props:{loteId:"central",quantidadeConfirmadas:0,
    linhas:[{linhaId:"a",resumo:"Pagamento",estado:"pendente",opcoes:["Pagamento de fatura"]},
      {linhaId:"b",resumo:"Compra",estado:"resolvida",categoria:"Outros"}]}};
  resposta(evento("componente",centralTeste)+evento("fim",{}));
  ok(el("confirmar").disabled,"pendência bloqueia");
  var tratamento=buscar("aria-label","Escolha o tratamento para Pagamento");
  tratamento.value="0";tratamento.onchange();
  ok(!el("confirmar").disabled,"decisão libera confirmação");
  buscar("textContent","Ver todas as movimentações").onclick();
  var categoria=buscar("aria-label","Alterar categoria");
  categoria.value="Lanche";categoria.oninput();
  el("confirmar").onclick();
  var revisao=JSON.parse(pedidos[pedidos.length-1].body);
  ok(revisao.decisoes.a===0 && revisao.categorias.b==="Lanche","revisão enviada");
  enviar("lote","","entradas");
  var entradas={nome:"BatchReviewDrawer",props:{loteId:"entradas",quantidadeConfirmadas:0,
    linhas:[{linhaId:"x",resumo:"Entrada",estado:"resolvida",categoria:"Outros",
      opcoes:["Receita","Transferência entre contas próprias","Empréstimo"]}]}};
  resposta(evento("componente",entradas)+evento("fim",{}));
  var tipoEntrada=buscar("aria-label","Tipo de entrada");
  tipoEntrada.value="2";tipoEntrada.onchange();
  el("confirmar").onclick();
  ok(JSON.parse(pedidos[pedidos.length-1].body).decisoes.x===2,"empréstimo recebido");
  capturas.forEach(function(c){
    enviar(c.rota,"",c.id);
    var x=pedidos[pedidos.length-1];
    ok(/Preparando/.test(el("estado").textContent),"antes do primeiro byte");
    x.status=200;
    // Cortes arbitrários, inclusive dentro do JSON e dos delimitadores.
    for(var i=0;i<c.raw.length;i+=37){
      x.responseText=c.raw.slice(0,i+37);
      x.onprogress();
    }
    x.onloadend();
    if(c.estado){
      ok(pedidos[pedidos.length-1].metodo==="GET","consulta de estado");
      resposta(JSON.stringify(c.estado));
    }
    ok(atual.resultado || c.estado,"diretiva válida");
    ok(el("painel")["data-component"]===c.nome,c.nome);
    ok(!/Consultando|indisponível|incerto/.test(el("estado").textContent),"recuperação");
  });
  enviar("entrada","","e");
  resposta(evento("erro",{codigo:"FALHA",mensagem:"Erro",referenciaRastreio:"ref123"}));
  ok(/ref123/.test(el("estado").textContent),"rastreio");
}
var document, XMLHttpRequest, crypto;
"""
lib.duk_safe_to_lstring.argtypes = [c_void_p, c_int, c_void_p]
lib.duk_safe_to_lstring.restype = c_char_p
try:
    lib.duk_get_global_string(ctx, b"eval")
    lib.duk_push_string(ctx, script.encode())
    if lib.duk_pcall(ctx, 1):
        raise RuntimeError(lib.duk_safe_to_lstring(ctx, -1, None).decode())
    print("OK: indicador, campos, recuperação, exclusão, restauração e ausência de reenvio")
finally:
    lib.duk_destroy_heap(ctx)
