"use strict";
var titulos = {
  SilentToast:"Lançamento registrado", TransactionConfirmCard:"Revise o lançamento",
  BatchReviewDrawer:"Movimentações encontradas", GuardrailGateModal:"Validação necessária",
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
function relatorioMensal(p,pai){
  function criar(destino,tag,conteudo,classe){
    var item=document.createElement(tag);
    if(classe)item.className=classe;
    item.textContent=conteudo;
    destino.appendChild(item);
    return item;
  }
  function mes(m){return m.slice(5)+"/"+m.slice(0,4);}
  function valores(destino,a,x,b,y){
    var linha=criar(destino,"div","","par");
    criar(criar(linha,"div",a),"b",dinheiro(x));
    criar(criar(linha,"div",b),"b",dinheiro(y));
  }
  var caixa=criar(pai,"div","","mensal");
  caixa.setAttribute("data-component","MonthlyReportCard");
  criar(caixa,"h3","Competência "+mes(p.competencia));
  valores(caixa,"Receitas",p.receitasCentavos,"Despesas",p.despesasCentavos);
  criar(caixa,"small","Transferências e pagamentos de fatura ficam fora dos totais. As despesas incluem tarifas confirmadas.");
  (p.divergencias||[]).forEach(function(r){
    var aviso=criar(caixa,"div","","alerta");
    criar(aviso,"h4","Divergência pendente"+(r.descricao?" · "+r.descricao:""));
    valores(aviso,"Registrado · "+mes(p.competencia),r.valorRegistradoCentavos,
      "Em revisão"+(r.competenciaCobrada?" · "+mes(r.competenciaCobrada):""),r.valorCobradoCentavos);
    criar(aviso,"small","Até a confirmação, somente o valor registrado entra no total.");
  });
  if(p.provisorias && p.provisorias.length){
    criar(caixa,"h4","Parcelas provisórias já incluídas nas despesas");
    p.provisorias.forEach(function(r){criar(caixa,"div",r.descricao+" · "+dinheiro(r.valorCentavos));});
  }
}
function compararParcela(destino,lote,linha,opcao){
  destino.textContent="Consultando a competência…";
  var x=new XMLHttpRequest();
  x.open("POST","/previa-relatorio");
  x.setRequestHeader("X-ChatTune","1");
  x.onloadend=function(){
    try{
      var c=JSON.parse(x.responseText);
      if(x.status!==200 || !valido("componente",c) || c.nome!=="MonthlyReportCard")throw Error();
      destino.textContent="";
      relatorioMensal(c.props,destino);
    }catch(e){destino.textContent="Não foi possível comparar. Confira se a revisão continua disponível.";}
  };
  x.send(JSON.stringify({loteId:lote,linhaId:linha,opcao:opcao}));
}
function central(c){
  var p=c.props, a=atual, pendentes=0, faltam=0, sugestoes=0;
  var pix=["pagamento","recebimento"].indexOf(el("documento").value)>=0;
  a.decisoes=a.decisoes||Object.create(null);
  a.categorias=a.categorias||Object.create(null);
  if(!a.revisao){
    if(a.rota==="confirmar" && !p.linhas.length){
      el("titulo").textContent="Revisão concluída";
      texto("Movimentações reconhecidas ou confirmadas: "+p.quantidadeConfirmadas);
    }else if(p.linhas.length)texto(p.linhas[p.linhas.length-1].resumo);
    return;
  }
  if(!p.linhas.length){
    el("titulo").textContent="Documento já importado";
    texto("Nenhuma movimentação nova encontrada.");
    return;
  }
  p.linhas.forEach(function(r){
    if(r.estado==="pendente"){
      pendentes++;
      if(!a.fora[r.linhaId] && !tem(a.decisoes,r.linhaId))faltam++;
    }else if(r.sugestao || r.categoria==="Outros")sugestoes++;
  });
  el("titulo").textContent=faltam?"Confira as pendências":"Tudo pronto para confirmar";
  if(p.quantidadeConfirmadas)texto(p.quantidadeConfirmadas+" já confirmadas anteriormente");
  texto((p.linhas.length-pendentes-sugestoes)+" identificadas · "+sugestoes+" para revisão opcional · "+faltam+" pendentes");
  if(pendentes && pendentes<p.linhas.length){
    texto(a.todas?"Mostrar só pendências":"Ver todas as movimentações","button").onclick=function(){
      a.todas=!a.todas;mostrar(c);
    };
  }
  p.linhas.forEach(function(r){
    var id=r.linhaId, escolha, editar;
    if(pendentes && !a.todas && r.estado!=="pendente")return;
    var bloco=texto("","article");
    function campo(tag,valor){
      var node=document.createElement(tag);
      node.textContent=valor;
      bloco.appendChild(node);
      return node;
    }
    if(r.estado==="pendente" && r.opcoes && r.opcoes.length){
      campo("strong",a.fora[id]?"Fora da importação":tem(a.decisoes,id)?"Escolha feita":"Revisão necessária");
      campo("div",r.resumo);
      escolha=campo("select","");
      escolha.setAttribute("aria-label","Escolha o tratamento para "+r.resumo);
      function opcao(nome,valor){
        var opt=document.createElement("option");
        opt.textContent=nome;opt.value=valor;escolha.appendChild(opt);
      }
      opcao("Escolha uma opção","");
      r.opcoes.forEach(function(nome,i){opcao(nome,String(i));});
      if(!r.parcela)opcao("Deixar de fora","fora");
      escolha.value=a.fora[id]?"fora":tem(a.decisoes,id)?String(a.decisoes[id]):"";
      if(r.parcela && a.decisoes[id]>0){
        var comparar=campo("button","Conferir no relatório mensal"), previa=campo("div","");
        previa.setAttribute("aria-live","polite");
        comparar.onclick=function(){compararParcela(previa,p.loteId,id,a.decisoes[id]);};
      }
      escolha.onchange=function(){
        delete a.fora[id];delete a.decisoes[id];
        if(this.value==="fora")a.fora[id]=true;
        else if(this.value!=="")a.decisoes[id]=Number(this.value);
        mostrar(c);
      };
    }else if(r.estado==="pendente"){
      texto(r.resumo);
      texto(a.fora[id]?"Trazer de volta à revisão":"Deixar de fora","button").onclick=function(){
        if(a.fora[id])delete a.fora[id];else a.fora[id]=true;
        mostrar(c);
      };
    }else{
      if(r.sugestao || r.categoria==="Outros")campo("small","Revisão opcional");
      campo("div",r.resumo);
      if(r.opcoes && r.opcoes.length){
        escolha=campo("select","");
        escolha.setAttribute("aria-label",r.saida?"Tipo de saída":"Tipo de entrada");
        r.opcoes.forEach(function(nome,i){
          var opt=document.createElement("option");
          opt.value=String(i);opt.textContent=nome;escolha.appendChild(opt);
        });
        escolha.value=String(a.decisoes[id]||0);
        escolha.onchange=function(){
          delete a.categorias[id];
          a.decisoes[id]=Number(this.value);
          mostrar(c);
        };
      }
      if(r.categoria && !a.decisoes[id]){
        editar=campo("details","");
        var rotulo=document.createElement("summary");
        rotulo.textContent="Categoria · "+(a.categorias[id]||r.categoria);
        editar.appendChild(rotulo);
        var entrada=document.createElement("input");
        entrada.setAttribute("aria-label","Alterar categoria");
        entrada.maxLength=48;entrada.value=a.categorias[id]||r.categoria;
        entrada.oninput=function(){
          var v=this.value.trim();
          if(v && v!==r.categoria)a.categorias[id]=v;else delete a.categorias[id];
          rotulo.textContent="Categoria · "+(v||r.categoria);
        };
        editar.appendChild(entrada);
      }
    }
  });
  a.conferirColunas=!!p.conferirColunas;
  if(a.conferirColunas){
    texto(pix?"Confira a data, o valor e o sentido do Pix.":"Confira as datas, descrições e valores com o original.");
    texto(pix?(a.conferiu?"Rever Pix":"Conferi o Pix"):(a.conferiu?"Rever colunas":"Conferi as colunas"),"button").onclick=function(){
      a.conferiu=!a.conferiu;mostrar(c);
    };
  }
  var confirmar=el("confirmar"), fora=Object.keys(a.fora).length;
  confirmar.hidden=false;
  confirmar.textContent=fora===p.linhas.length?"Concluir sem importar":fora?"Confirmar · "+fora+" de fora":"Confirmar";
  confirmar.disabled=!!faltam || !!p.requerConfirmacaoCompetencia || (a.conferirColunas && !a.conferiu);
}

function mostrar(c) {
  var p=c.props;
  el("painel").hidden=false;
  el("painel").setAttribute("data-component",c.nome);
  el("titulo").textContent=titulos[c.nome];
  el("detalhes").textContent="";
  el("confirmar").hidden=true;
  if (c.nome==="BatchReviewDrawer") {
    central(c);
  } else if(c.nome==="SilentToast"){
    mostrarGravacao(p);
  } else if(c.nome==="TransactionConfirmCard") {
    revisarEntrada(p);
  } else if(c.nome==="MonthlyReportCard"){
    relatorioMensal(p,el("detalhes"));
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
        "Revisão atualizada. Confira os dados antes de confirmar.":a.revisao?"Movimentações encontradas":"Resultado recuperado");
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
    travar(atual.revisao?"Movimentações encontradas":atual.resultado.nome==="TransactionConfirmCard"?"Revise a despesa":"Concluído");
    mostrar(atual.resultado);
    if(atual.tabela && atual.resultado.nome==="GuardrailGateModal" &&
       /cabeçalho|colunas/i.test(atual.resultado.props.mensagem)){
      texto("Tentar identificar as colunas automaticamente","button").onclick=function(){
        analisarLayout(atual.tabela,crypto.randomUUID().replace(/-/g,""));
      };
    }
    return true;
  }
  return false;
}
function enviar(rota,corpo,id,mapa){
  var a=atual={rota:rota,id:id,lote:rota==="lote"||rota==="confirmar",revisao:false,
               linhas:Object.create(null),fora:Object.create(null)};
  if(rota==="lote" && !mapa && /\.(csv|xlsx)$/i.test(corpo.name||"")) a.tabela=corpo;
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
  var controles=["documento","origem","competencia","arquivo"];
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
  if(typeof location!=="undefined" && location.search==="?relatorio"){
    el("importar").hidden=true;
    el("alternar").href="/";
    el("alternar").textContent="Importar documento";
    el("consultaMes").hidden=false;
    var hoje=new Date(),campoMes=el("mesRelatorio");
    campoMes.value=hoje.getFullYear()+"-"+("0"+(hoje.getMonth()+1)).slice(-2);
    function consultarMes(){
      if(!valido("mes",campoMes.value)){travar("Informe a competência no formato AAAA-MM.");return;}
      enviar("relatorio",JSON.stringify({competencia:campoMes.value}),crypto.randomUUID().replace(/-/g,""));
    }
    el("consultaMes").onsubmit=function(e){e.preventDefault();consultarMes();};
    el("tentar").onclick=consultar;
    consultarMes();
    return;
  }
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
  var arquivo;
  if(typeof location!=="undefined" && location.search==="?manual"){
    el("importar").hidden=true;
    el("manual").hidden=false;
    el("alternar").href="/";
    el("alternar").textContent="Importar documento";
  }
  function comprovante(){
    return ["pagamento","recebimento"].indexOf(el("documento").value)>=0;
  }
  el("documento").onchange=function(){
    arquivo=null;
    el("envio").hidden=!this.value;
    el("dependencias").hidden=true;
    el("mesDocumento").hidden=this.value!=="fatura";
    el("arquivo").accept=comprovante()?".png,.jpg,.jpeg,.pdf":".csv,.ofx,.pdf,.xlsx,.zip";
    el("rotuloArquivo").textContent=comprovante()?"Selecione um Pix em PNG, JPG ou PDF":"Selecione um PDF, Excel (.xlsx), CSV, OFX ou ZIP";
  };
  el("arquivo").onchange=function(){
    if(!this.files.length) return;
    arquivo=this.files[0];
    this.value="";
    el("dependencias").hidden=false;
    if(el("origem").value.trim() && (el("documento").value!=="fatura" || el("competencia").value)) el("continuar").onclick();
  };
  el("continuar").onclick=function(){
    if(!arquivo || !el("origem").value.trim() ||
       (el("documento").value==="fatura" && !el("competencia").value)){
      travar("Informe o apelido e, para faturas, o mês.");
      return;
    }
    el("importar").hidden=true;
    el("novo").hidden=false;
    enviar("lote",arquivo,crypto.randomUUID().replace(/-/g,""));
    arquivo=null;
  };
  el("tentar").onclick=consultar;
  el("confirmar").onclick=function(){
    if(atual.revisao&&!this.disabled){
      var excluir=Object.keys(atual.fora);
      var pedido=atual.conferirColunas?{conferiuColunas:atual.conferiu,excluir:excluir}:excluir;
      if(Object.keys(atual.decisoes).length || Object.keys(atual.categorias).length){
        pedido={excluir:excluir,conferiuColunas:!!atual.conferiu,decisoes:atual.decisoes,categorias:atual.categorias};
      }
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
