"use strict";
var titulos = {
  SilentToast:"Lançamento registrado", TransactionConfirmCard:"Revise o lançamento",
  BatchReviewDrawer:"Revise o lote", GuardrailGateModal:"Validação necessária",
  MonthlyReportCard:"Relatório mensal"
};
var tipos, atual;
function el(id) { return document.querySelector("#"+id); }
function tem(o,k) { return Object.prototype.hasOwnProperty.call(o,k); }
function objeto(v) { return v !== null && typeof v === "object" && !Array.isArray(v); }
function valido(t,v) {
  if (Array.isArray(t)) return t.indexOf(v)>=0;
  if (t[0]==="*") return Array.isArray(v) && v.every(function(x){return valido(t.slice(1),x);});
  if (t==="texto") return typeof v==="string" && !!v.trim();
  if (t==="booleano") return typeof v==="boolean";
  if (t==="inteiro") return typeof v==="number" && v>=0 && v<=9007199254740991 && Math.floor(v)===v;
  if (t==="mes" || t==="data") {
    if (typeof v!=="string") return false;
    var s=v+(t==="mes"?"-01":""), d=new Date(s+"T00:00:00Z");
    return /^\d{4}-\d\d-\d\d$/.test(s) && s.slice(0,4)!=="0000" &&
      !isNaN(d.getTime()) && d.toISOString().slice(0,10)===s;
  }
  if (Array.isArray(tipos[t])) return tipos[t].indexOf(v)>=0;
  if (!objeto(v)) return false;
  if (t==="componente") return Object.keys(v).length===2 && typeof v.nome==="string" &&
    tem(titulos,v.nome) && valido(v.nome,v.props);
  var spec=tipos[t];
  if (!spec || !Object.keys(v).every(function(k){return k.slice(-1)!=="?" && (tem(spec,k)||tem(spec,k+"?"));})) return false;
  if (!Object.keys(spec).every(function(k){
    var key=k.replace(/\?$/,"");
    return tem(v,key)?valido(spec[k],v[key]):key!==k;
  })) return false;
  if (t==="BatchReviewDrawer") {
    var ids=Object.create(null);
    return v.linhas.every(function(r){if(tem(ids,r.linhaId)) return false; ids[r.linhaId]=true; return true;});
  }
  return true;
}
function texto(s,tag) {
  var p=document.createElement(tag||"p");
  p.textContent=s;
  el("detalhes").appendChild(p);
  return p;
}
function travar(msg) {
  el("confirmar").disabled=true;
  el("estado").textContent=msg;
  el("tentar").hidden=true;
}
function dinheiro(n){return "R$ "+Math.floor(n/100)+","+("0"+n%100).slice(-2);}
function encerrada(r){
  if(r.estado!=="encerrado" || !valido("texto",r.mensagem)) return false;
  el("detalhes").textContent="";
  el("painel").hidden=true;
  travar(r.mensagem);
  atual.resultado=null;
  return true;
}
function revisarEntrada(p){
  var a=atual, campos={}, ocupado=false;
  var nomes={descricao:"Descrição",valorCentavos:"Valor em centavos",data:"Data",
             contaOuCartaoId:"Conta",categoriaId:"Categoria (opcional)"};
  Object.keys(nomes).forEach(function(k){
    var falta=p.faltantes.indexOf(k)>=0;
    texto((falta?"Informe ":tem(p.sugestoes,k)?"Sugestão · ":"")+nomes[k]);
    var input=campos[k]=texto("","input");
    input.setAttribute && input.setAttribute("aria-label",nomes[k]);
    input.name=k;
    input.type=k==="data"?"date":k==="valorCentavos"?"number":"text";
    input.value=tem(p.sugestoes,k)?String(p.sugestoes[k]):"";
  });
  function lerCampos(){
    var dados={};
    Object.keys(campos).forEach(function(k){
      var v=campos[k].value.trim();
      if(v) dados[k]=k==="valorCentavos"?Number(v):v;
    });
    return dados;
  }
  texto("Consultar categoria e possíveis duplicidades","button").onclick=function(){
    var dados=lerCampos();
    if(!dados.descricao||dados.contaOuCartaoId!=="pix-local"||!valido("Sugestoes",dados)){
      travar("Confira a descrição e a conta pix-local.");
      return;
    }
    if(dados.categoriaId===p.categoriaRegra) delete dados.categoriaId;
    decidir({decisao:"consultar",correcoes:dados});
  };
  texto(p.categoriaRegra?"Regra atual para "+p.sugestoes.descricao+" · "+p.categoriaRegra:
    "Você pode lembrar a categoria para este estabelecimento nesta conta.");
  texto("Próximas despesas");
  var regra=texto("","select");
  regra.name="regra";
  regra.setAttribute("aria-label","Próximas despesas");
  function opcao(valor,nome){
    var item=document.createElement("option");
    item.textContent=nome;
    item.value=valor;
    regra.appendChild(item);
  }
  opcao("manter","Aplicar somente a esta despesa");
  opcao("atualizar","Lembrar categoria e sempre revisar");
  opcao("automatizar","Gravar automaticamente entradas Pix explícitas com esta categoria");
  if(p.regraAutomatica) texto("A gravação automática está ativa para este estabelecimento.");
  if(p.categoriaRegra) opcao("desativar","Desativar regra");
  regra.value="manter";
  texto("A escolha vale ao confirmar uma nova compra. Despesas anteriores permanecem iguais.");
  function decidir(pedido){
    if(a!==atual||ocupado) return;
    pedido.versao=p.versao||0;
    ocupado=true;
    travar("Processando decisão…");
    var x=new XMLHttpRequest();
    x.open("POST","/decidir/"+a.id);
    x.setRequestHeader("X-ChatTune","1");
    x.onloadend=function(){
      if(a!==atual)return;
      if(x.status===409){consultar();return;}
      if(x.status===422){
        ocupado=false;
        travar("Revise os campos e a compra selecionada.");
        return;
      }
      if(x.status===200){
        try{
          var resposta=JSON.parse(x.responseText);
          if(encerrada(resposta))return;
          if(pedido.decisao==="consultar"){
            conferir(resposta.componente);
            a.resultado=resposta.componente;
            mostrar(a.resultado);
            travar(a.resultado.props.categoriaRegra?"Categoria encontrada. Confira a sugestão.":"Nenhuma regra encontrada.");
            return;
          }
        }catch(e){}
      }
      consultar();
    };
    x.send(JSON.stringify(pedido));
  }
  p.possiveisDuplicados.forEach(function(r){
    var aviso=p.sugestoes.valorCentavos!==r.valorCentavos?"Valor divergente":"Possível duplicidade";
    texto(aviso+" · "+r.descricao+" · "+r.data+" · "+dinheiro(r.valorCentavos));
    texto("Mesma compra","button").onclick=function(){
      decidir({decisao:"mesma",candidato:r.lancamentoId});
    };
  });
  texto("Confirmar nova compra","button").onclick=function(){
    var dados=lerCampos();
    if(!dados.categoriaId&&(regra.value==="atualizar"||regra.value==="automatizar"||p.sugestoes.categoriaId)){
      travar("Informe a categoria desta despesa.");
      return;
    }
    if(!valido("Sugestoes",dados)||!dados.descricao||!dados.data||!dados.valorCentavos||dados.contaOuCartaoId!=="pix-local"){
      travar("Informe descrição, data, valor positivo em centavos e conta pix-local.");
      return;
    }
    decidir({decisao:"nova",correcoes:dados,regra:regra.value});
  };
  texto("Descartar revisão","button").onclick=function(){decidir({decisao:"fechar"});};
}
function mostrarGravacao(p){
  var a=atual;
  texto(p.mensagem);
  var botao=texto("Desfazer","button");
  botao.onclick=function(){
    if(a!==atual||botao.disabled)return;
    botao.disabled=true;
    travar("Desfazendo despesa…");
    var x=new XMLHttpRequest();
    x.open("POST","/desfazer/"+a.id);
    x.setRequestHeader("X-ChatTune","1");
    x.onloadend=function(){
      if(a!==atual)return;
      if(x.status===409){
        travar("Não foi possível desfazer. Confira se a despesa foi alterada.");
        return;
      }
      if(x.status===200){
        try{if(encerrada(JSON.parse(x.responseText)))return;}catch(e){}
      }
      consultar();
    };
    x.send(JSON.stringify({referenciaDesfazer:p.referenciaDesfazer}));
  };
}
function mostrar(c) {
  var p=c.props;
  el("painel").hidden=false;
  el("painel").setAttribute("data-component",c.nome);
  el("titulo").textContent=titulos[c.nome];
  el("detalhes").textContent="";
  el("confirmar").hidden=true;
  if (c.nome==="BatchReviewDrawer") {
    texto("Já confirmadas: "+p.quantidadeConfirmadas);
    var pendente=false;
    p.linhas.forEach(function(r){
      var id=r.linhaId;
      texto(r.resumo);
      if(r.estado==="pendente" && !atual.fora[id]) pendente=true;
      if(atual.revisao && r.estado==="pendente"){
        texto(atual.fora[id]?"Trazer de volta à revisão":"Deixar de fora","button").onclick=function(){
          if(!atual.revisao) return;
          if(atual.fora[id]) delete atual.fora[id]; else atual.fora[id]=true;
          mostrar(c);
        };
      }
    });
    el("confirmar").hidden=!atual.revisao;
    atual.conferirColunas=!!p.conferirColunas;
    if(atual.revisao && atual.conferirColunas){
      texto("A IA local identificou as colunas deste arquivo. Compare datas, descrições e valores com o original.");
      texto(atual.conferiu?"Rever colunas":"Conferi as colunas","button").onclick=function(){
        atual.conferiu=!atual.conferiu;
        mostrar(c);
      };
    }
    el("confirmar").disabled=!atual.revisao || pendente || !!p.requerConfirmacaoCompetencia ||
      (atual.conferirColunas && !atual.conferiu);
  } else if(c.nome==="SilentToast"){
    mostrarGravacao(p);
  } else if(c.nome==="TransactionConfirmCard") {
    revisarEntrada(p);
  } else if(c.nome==="MonthlyReportCard"){
    texto(p.competencia+" · Receitas "+dinheiro(p.receitasCentavos)+" · Despesas "+dinheiro(p.despesasCentavos));
    (p.divergencias||[]).forEach(function(r){
      texto(dinheiro(r.valorRegistradoCentavos)+" · Em revisão "+dinheiro(r.valorCobradoCentavos));
    });
  } else texto(p.mensagem+(p.referenciaRastreio?" · "+p.referenciaRastreio:""));
}
function falha(e){
  atual.revisao=false;
  travar(e.codigo+" · "+e.mensagem+" · Referência "+e.referenciaRastreio);
}
function conferir(c){
  if(!valido("componente",c) || (atual.lote && c.nome!=="GuardrailGateModal" && (c.nome!=="BatchReviewDrawer" || c.props.loteId!==atual.id))
     || (!atual.lote && c.nome==="BatchReviewDrawer")
     || (c.nome==="TransactionConfirmCard" && c.props.interacaoId!==atual.id)) throw Error();
}
function consultar(){
  var a=atual;
  a.revisao=false;
  travar("Consultando estado atual…");
  function incerto(){
    travar(a.lote?"Consulta indisponível.":"Resultado incerto. Confira o histórico antes de continuar.");
    el("tentar").hidden=!a.lote;
  }
  if(!a.id) return incerto();
  var x=new XMLHttpRequest();
  x.open("GET","/estado/"+a.id);
  x.onloadend=function(){
    if(a!==atual) return;
    try {
      if(x.status!==200) throw Error();
      var r=JSON.parse(x.responseText);
      if(r.estado==="erro" && valido("erro",r.erro)) return falha(r.erro);
      if(!a.lote && encerrada(r))return;
      conferir(r.componente);
      if(a.lote && r.estado==="processando"){
        if(r.componente.props.linhas.length) mostrar(r.componente);
        return setTimeout(function(){if(a===atual) consultar();},300);
      }
      if(r.estado!=="concluido" && !(a.lote && r.estado==="revisao")) throw Error();
      a.revisao=r.estado==="revisao";
      travar(r.componente.nome==="TransactionConfirmCard"?
        "Revisão atualizada. Confira os dados antes de confirmar.":a.revisao?"Revise o lote":"Resultado recuperado");
      mostrar(r.componente);
    } catch(e){incerto();}
  };
  x.send();
}
function receber(t,v){
  if(["processing_status","linha","componente","fim","erro"].indexOf(t)<0 || !valido(t,v)) throw Error();
  if(t==="erro"){falha(v);return true;}
  if(t==="processing_status") travar(v.mensagem);
  if(t==="linha"){
    if(!atual.lote || v.loteId!==atual.id) throw Error();
    atual.linhas[v.linha.linhaId]=v.linha;
    mostrar({nome:"BatchReviewDrawer",props:{quantidadeConfirmadas:0,
      linhas:Object.keys(atual.linhas).map(function(k){return atual.linhas[k];})}});
  }
  if(t==="componente"){conferir(v);atual.resultado=v;}
  if(t==="fim"){
    if(!atual.resultado) throw Error();
    atual.revisao=atual.rota==="lote" && atual.resultado.nome==="BatchReviewDrawer";
    travar(atual.revisao?"Revise o lote":atual.resultado.nome==="TransactionConfirmCard"?"Revise a despesa":"Concluído");
    mostrar(atual.resultado);
    return true;
  }
  return false;
}
function enviar(rota,corpo,id,mapa){
  var a=atual={rota:rota,id:id,lote:rota==="lote"||rota==="confirmar",revisao:false,
               linhas:Object.create(null),fora:Object.create(null)};
  travar("Preparando envio…");
  if(rota!=="confirmar") el("painel").hidden=true;
  var x=new XMLHttpRequest(), pos=0, encerrado=false;
  x.open("POST","/"+rota+"/"+id);
  if(rota==="lote" && el("documento").value){
    if(mapa)x.setRequestHeader("X-Layout",JSON.stringify(mapa));
    x.setRequestHeader("X-Documento",el("documento").value);
    x.setRequestHeader("X-Origem",encodeURIComponent(el("origem").value.trim()));
    x.setRequestHeader("X-Competencia",el("competencia").value);
  }
  x.setRequestHeader("X-ChatTune","1");
  function ler(){
    if(a!==atual||encerrado) return;
    try{
      if(x.status!==200 || !/^text\/event-stream\b/i.test(x.getResponseHeader("Content-Type"))) throw Error();
      var s=x.responseText, fim;
      while((fim=s.indexOf("\n\n",pos))>=0){
        var bloco=s.slice(pos,fim); pos=fim+2;
        if(bloco[0]===":") continue;
        var m=/^event: (\w+)\ndata: (.+)$/.exec(bloco);
        if(!m) throw Error();
        if(receber(m[1],JSON.parse(m[2]))){encerrado=true;return;}
      }
    }catch(e){encerrado=true;consultar();}
  }
  x.onprogress=ler;
  x.onloadend=function(){
    ler();
    if(a===atual&&!encerrado){encerrado=true;consultar();}
  };
  x.send(corpo);
}
function analisarLayout(arquivo,id){
  var a=atual={id:id,revisao:false};
  travar("Interpretando o cabeçalho com o modelo local…");
  el("painel").hidden=true;
  var x=new XMLHttpRequest();
  x.open("POST","/layout");
  x.timeout=75000;
  x.setRequestHeader("X-ChatTune","1");
  var controles=["documento","origem","competencia","arquivo","usarLLM"];
  function bloquear(v){controles.forEach(function(k){el(k).disabled=v;});}
  bloquear(true);
  x.onloadend=function(){
    bloquear(false);
    if(a!==atual)return;
    try{
      var r=JSON.parse(x.responseText);
      if(x.status===200 && r && ["data","descricao","valor"].every(function(k){return valido("inteiro",r[k]);})){
        enviar("lote",arquivo,id,r);
        return;
      }
      if(valido("texto",r.erro)){travar(r.erro);return;}
    }catch(e){}
    travar("Análise indisponível. Confira o modelo local ou use o leitor normal.");
  };
  x.send(arquivo);
}
function iniciar(schema){
  tipos=schema;
  el("registrarPix").disabled=false;
  el("rapida").onsubmit=function(e){
    e.preventDefault();
    var entrada=el("textoPix"), valor=entrada.value.trim();
    if(!valor)return;
    entrada.value="";
    enviar("entrada",JSON.stringify({texto:valor}),crypto.randomUUID().replace(/-/g,""));
  };
  el("avulsa").disabled=false;
  el("avulsa").onclick=function(){
    enviar("entrada",JSON.stringify({contaOuCartaoId:"pix-local"}),crypto.randomUUID().replace(/-/g,""));
  };
  el("documento").onchange=function(){
    el("mesDocumento").hidden=this.value!=="fatura";
  };
  el("arquivo").onchange=function(){
    if(!this.files.length) return;
    var arquivo=this.files[0];
    this.value="";
    if(el("documento").value && (!el("origem").value.trim() ||
        (el("documento").value==="fatura" && !el("competencia").value))){
      travar("Informe o apelido e, para faturas, a competência. Depois selecione o arquivo.");
      return;
    }
    var id=crypto.randomUUID().replace(/-/g,"");
    if(el("usarLLM").checked)analisarLayout(arquivo,id);
    else enviar("lote",arquivo,id);
  };
  el("tentar").onclick=consultar;
  el("confirmar").onclick=function(){
    if(atual.revisao&&!this.disabled){
      var excluir=Object.keys(atual.fora);
      var pedido=atual.conferirColunas?{conferiuColunas:atual.conferiu,excluir:excluir}:excluir;
      enviar("confirmar",JSON.stringify(pedido),atual.id);
    }
  };
}
if(typeof window!=="undefined"){
  el("arquivo").disabled=true;
  fetch("/contrato.json").then(function(r){return r.json();}).then(function(s){
    iniciar(s);el("arquivo").disabled=false;
  }).catch(function(){travar("Contrato indisponível. Recarregue a página.");});
}
