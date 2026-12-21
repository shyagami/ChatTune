# ChatTune • Validação local em 18/12/2026

Complemento à conciliação inicial. Base 09a995a com alterações locais. Dados fictícios.
Executar na pasta app com Python 3.13.

- `python3 -B -m unittest discover -s tests` passou nos 36 testes.
- `python3 -B tests/check_upload.py` passou com fonte simulada.

## CTUNE-7 • Critérios técnicos atendidos no SQLite local

D01 aprovada em D01.md. tests/test_competencia.py executa a matriz tests/CTUNE-7.csv.

| Critério | Esperado e observado |
|---|---|
| CTUNE-21 | R$ 45,90 gravados como 4590 centavos. Operação de 24/06 corrigida para 25/06, competência alterada de junho para julho, criação em 01/09 preservada. Campos inválidos recusados sem lançamento. |
| CTUNE-20 | Pix de 25/06 permanece em junho. Crédito em 25/06 com fechamento 25 passa para julho. Fechamento 31 ajustado a 28 ou 29 em fevereiro. Dezembro passa para janeiro. |
| CTUNE-26 | Após duas confirmações, junho fica sem ocorrências e julho contém 4590 centavos em uma única ocorrência. |

## CTUNE-9 • Auditoria e concorrência

tests/test_auditoria.py cobre CTUNE-23, 24 e 25. Duas conexões SQLite confirmam a mesma chave e envio. Valores iguais resultam em um evento. Com valores diferentes, apenas uma confirmação é aceita. Desfazer restaura R$ 100 em junho. Esse teste caracteriza o comportamento local. Não resolve a identificação de linhas indistinguíveis entre arquivos nem comprova a origem física de um reenvio.

## CTUNE-17 • Contrato e medição

Ver CTUNE-17.md. O ensaio de upload comprova indicação imediata e seleção local dos cinco componentes. Sem homologação do transporte ou dos tempos de servidor. D02 e D06 aguardam decisão.

## CTUNE-8 • Revisão local da Sprint 2

tests/test_parcelas.py cobre CTUNE-30, 33 e 35. RevisaoParcela recebe uma parcela candidata já identificada. O formulário local exibe R$ 100 provisórios e R$ 101 cobrados. A confirmação repetida produz um único vínculo. Os totais ficam em R$ 101, R$ 100 e R$ 100. Após desfazer, o formulário antigo não pode renovar o vínculo.

O teste tests/test_importacao_parcelas.py cobre a seleção no formulário local de Lote para OFX e linhas de CSV. Livro.gravar_compra registra as posições da compra. Para cada despesa com parcelas provisórias na mesma competência, o usuário escolhe uma delas ou registra uma nova despesa. O reenvio com a mesma chave de origem reconhece o vínculo ativo. Duas cobranças para a mesma parcela cancelam a gravação integral do lote e permitem corrigir a seleção.

Na prévia de PDF, tests/check_previa.py verifica a troca de competência e de natureza com um seletor simulado. tests/check_lote_pdf.py usa a fatura autorizada em base isolada e cobre seleção, conflito, categoria, reenvio e reversão. A categoria escolhida é uma edição auditada e permanece após desfazer o vínculo. Lançamentos antigos sem identificação de compra permanecem fora da lista de candidatas.

### Retomada em 21/12/2026 — CTUNE-8

Em 21/12, o Chromium headless executou a prévia com a fatura autorizada em servidor local e banco temporário separado por resolução. Foram usados 360 × 800 com emulação móvel e 1366 × 768 em modo desktop.

- [x] O resumo abaixo do seletor exibiu os valores provisório e cobrado e o aviso de divergência. A largura do conteúdo coincidiu com a largura disponível de 294 e 766 pixels, respectivamente. A página ficou sem rolagem horizontal.
- [x] Trocar a competência e voltar à original limpou a seleção e o resumo. A mudança para transferência ocultou o seletor e limpou o resumo.
- [x] O recibo confirmou duas gravações, um vínculo e uma nova despesa. O reenvio reconheceu as duas e deixou 12 linhas em revisão.
- Adiado em 21/12, sem bloquear a sprint. Após a integração das telas e definição do Design System, inspecionar visualmente o seletor aberto e o resumo no celular físico e no computador. A automação verificou o texto e as dimensões do conteúdo renderizado.

Permanece em aberto o tratamento de parcelas antigas sem identificação de compra.

## CTUNE-11 • Revisão avulsa local em 21/12/2026

CTUNE-29 e CTUNE-31, cobertura parcial em tests/test_avulsa.py. O cenário começa com uma despesa de R$ 45,90 em 24/06/2026. A sugestão Pix da Padaria Sol vem sem data e a revisão recebe o candidato explicitamente. O cartão indica a data ausente. Fechar descarta a revisão sem escrita. A mesma compra mantém um lançamento e R$ 45,90. Uma nova compra com a data preenchida resulta em dois lançamentos e R$ 91,80. Repetir a confirmação na mesma revisão é rejeitado. Um candidato alterado exige nova consulta.

No servidor local SSE, tests/upload.html abre a revisão pelo botão “Nova despesa Pix”. O cliente permite corrigir campos, descartar, confirmar nova compra ou selecionar um candidato fornecido pelo servidor. tests/check_upload.py simula a interação e verifica o bloqueio de clique duplo. tests/check_sse.py exercita a rota /decidir com SQLite temporário e busca de candidatos por conta. O descarte deixa zero despesas, a nova compra deixa uma, a repetição idêntica devolve o mesmo recibo, a mesma compra mantém uma e outra compra confirmada eleva o total a duas.

### D03 • Busca de candidatos e concorrência

D03 aprovada em 21/12/2026. O fluxo local de nova compra cobre a conta pix-local. A página local é independente da prévia de PDF na VPN.

- tests/test_avulsa.py verifica os dois limites da janela de três dias na virada do ano, separação por conta, normalização do estabelecimento e divergência de valor. Se surgir outra compra enquanto a revisão está aberta, a confirmação devolve uma prévia atualizada.
- python3 -B tests/check_sse.py --concorrencia verifica quatro confirmações simultâneas com uma só gravação e respostas iguais. Uma versão antiga da revisão recebe HTTP 409, inclusive na segunda tentativa. A confirmação do lote CSV também aceita a repetição do mesmo pedido após queda da conexão.
- Os recibos de repetição são mantidos em memória durante a execução do servidor. Falta validar recuperação após reinício e cruzamento PDF/CSV.

### CTUNE-32 • Regras de categoria na entrada Pix

Em 21/12/2026, o fluxo local passou a consultar regras por conta e descrição normalizada conforme D03. Em “Nova despesa Pix”, preencha a descrição e selecione “Consultar categoria e possíveis duplicidades”. A consulta não grava despesas. Preencha também data e valor para verificar duplicidades.

A opção padrão aplica a categoria somente à despesa atual. “Lembrar categoria” cria uma sugestão para as próximas compras. Uma regra existente pode ser atualizada ou desativada na confirmação de uma nova compra. O descarte e a escolha “Mesma compra” preservam a regra e o lançamento original. A prévia de PDF na VPN continua independente.

- tests/test_regras.py cobre normalização, isolamento por conta, exceção pontual, atualização, desativação, abandono, conflito entre revisões e reversão da mudança de regra quando a gravação da despesa falha.
- tests/check_sse.py --concorrencia usa HTTP real e SQLite temporário. A categoria de Loja Central passa de Outros para Saúde. Desativar a regra elimina a próxima sugestão e a primeira despesa permanece em Outros. O exemplo automático de Padaria Sol é preparado apenas na base de teste.
- tests/check_upload.py verifica a consulta e as opções de correção no cliente com DOM e transporte simulados. Lembrar uma categoria mantém a revisão obrigatória. A CTUNE-10 oferece uma autorização separada para gravar automaticamente.

### CTUNE-10 • Entrada rápida Pix em 21/12/2026

No servidor local, abra “Nova despesa Pix”, preencha os campos e selecione “Gravar automaticamente entradas Pix explícitas com esta categoria” para as próximas despesas. Confirme a compra. Para testar com a mesma loja, escolha uma data fora da janela de três dias da D03.

Na entrada rápida, use `Padaria Sol | 45,90 | 24/06/2026 | Pix`. O formato adotado requer quatro campos separados por barras verticais. Pix identifica a única conta pix-local deste ambiente. A entrada rápida aceita centavos com vírgula e agrupamento de milhares com ponto. Não há teto de negócio. Aplica-se o intervalo de inteiros exatos do contrato JSON.

- CTUNE-27. Só o texto explícito com regra automática ativa e sem candidato grava diretamente. Campos sugeridos, conta ausente, total ambíguo, data inválida, estabelecimento desconhecido ou regra sem automação abrem revisão. O lote segue o fluxo próprio.
- CTUNE-22. A gravação e a referência de desfazer estão na mesma transação SQLite. No teste HTTP, R$ 45,90 mais R$ 1.000.000,01 resultam em R$ 1.000.045,91. Desfazer duas vezes mantém o total em R$ 45,90. O histórico é preservado. A despesa desfeita sai dos totais e dos candidatos mesmo ao reabrir o banco. Uma edição posterior impede a reversão pelo recibo antigo.
- CTUNE-28. Em loopback, cinco aquecimentos e 100 gravações sequenciais com datas espaçadas em quatro dias. Resposta completa no servidor com p95 de 21,44 ms e máximo de 25,47 ms. A meta era p95 inferior a 200 ms. A medição não inclui renderização ou latência dos dispositivos externos.

Reprodução com `python3 -B -m unittest discover -s tests`, `python3 -B tests/check_upload.py` e `python3 -B tests/check_sse.py --concorrencia --medir`. A última execução atualiza tests/medicoes-sse.json. Os testes da interface usam DOM simulado.

## CTUNE-55 • Matriz de importação para CTUNE-18

Escopo de 21/12/2026. Validar fatura de cartão e extrato de conta em CSV, PDF e OFX. A entrada rápida Pix da CTUNE-10 não se aplica a lotes. Usar amostras sanitizadas na [CTUNE-55](https://geniaitech.atlassian.net/browse/CTUNE-55) e manter arquivos financeiros fora do Git.

| Documento | CSV | PDF | OFX |
|---|---|---|---|
| Fatura | Lote sintético com compras positivas. Conferir colunas e sinais do emissor. | Fatura Nubank de referência na CTUNE-17. Validar equivalência com os outros formatos. | Validar estrutura de cartão, compras, pagamentos e estornos. |
| Extrato | Campos com saídas negativas testados. Validar leitura do arquivo completo. | Validar identificação de movimentações e exclusão de saldos. | Leitor XML de uma conta testado. Conferir estrutura e identificadores do banco. |

Para cada combinação, conferir datas, competência, sinais, valores em centavos, natureza e contagem antes e depois da confirmação. A prévia não altera totais. Tratar estorno ou natureza incerta por revisão. Verificar descarte e reenvio parcial. Reimportar o mesmo período em outro formato e conferir que a mesma compra não gera uma segunda despesa. Preservar duas compras legítimas com data, valor e descrição iguais. Cruzar pagamento no extrato com crédito na fatura sem somar nova despesa ou receita. Registrar evidências sanitizadas por formato, sem incluir dados pessoais.

### CTUNE-55 • Resultados de compatibilidade em 21/12/2026

O formulário local em tests/upload.html envia tipo do documento, apelido de origem e competência de fatura. Informe o mesmo apelido ao importar outro formato da mesma conta ou cartão. Use apelidos diferentes para contas distintas. Para extratos, a competência vem da data de cada linha. A homologação VPN de PDF é outro serviço.

| Amostra | Leitura verificada |
|---|---|
| Fatura CSV | 38 linhas com valores brasileiros, incluindo créditos negativos |
| Faturas OFX | 38 e 32 linhas com cabeçalho OFX 1.02, sinais invertidos em relação ao CSV e identificadores repetidos |
| Fatura PDF | 14 linhas no layout Nubank da CTUNE-17 |
| Extrato PDF | 10 movimentos no layout com descrição e valor seguidos da data. O saldo do cabeçalho foi excluído |
| Extrato XLSX | 29 movimentos de uma folha com cabeçalho após os dados cadastrais. A coluna saldo foi excluída |
| Extrato OFX e CSV | Cobertura sintética de XML e SGML, CSV com separador ponto e vírgula e codificação Windows-1252. Faltam amostras reais |
| ZIP | Leitura em memória de um documento desprotegido. O anexo protegido solicita o arquivo extraído |

Em dois bancos lógicos de teste com apelidos diferentes, a comparação do CSV com o OFX de 38 linhas confirmou os mesmos pares de data, descrição e valor normalizado, inclusive multiplicidade. Nos dois sentidos, 35 despesas confirmadas na primeira passagem, três créditos em revisão e zero novas despesas na segunda. Os candidatos de outro arquivo ficam pendentes. Esta tela permite excluí-los da confirmação. A resolução individual de conflitos de lote ainda está pendente.

O identificador bancário é usado quando único no OFX da origem. Sem identificador confiável, o hash do arquivo e a posição preservam linhas repetidas no mesmo documento. Para outro arquivo da mesma origem, aplica-se a janela de três dias da D03. As verificações entre arquivos abrangem as importações registradas por este leitor. Layouts de PDF e planilha variam entre instituições. O reconhecimento dos exemplos não confirma compatibilidade universal.

Instale a dependência de PDF de requirements-importacao.txt. Execute `python3 -B -m unittest discover -s tests` para os casos sintéticos e `python3 -B tests/check_arquivos.py` para o ensaio HTTP local com as amostras privadas disponíveis. O ensaio usa arquivos nomeados pelo ID do anexo em .privado/ctune55 e a fatura de referência em .privado/fatura.pdf. Nenhum documento deve ser versionado.

### Contrato financeiro v1 e interpretação local

tests/test_interpretador.py cobre o exemplo fictício, a inversão de sinais de faturas, a competência de outro ano, o reconhecimento de colunas alternativas e a recusa de ambiguidades. A validação bloqueia alteração de valor, data ou descrição, exclusão ou troca de posição de linhas e propriedades extras.

No teste HTTP de colunas sugeridas, o servidor recusa confirmar sem conferência. Após conferência, grava uma única linha de R$ 19,90 e ignora o saldo. O teste de cliente simulado confere a habilitação do botão e o envio do aceite. O teste privado tests/check_arquivos.py passou novamente com o contrato ativo nos formatos CSV, OFX, PDF e XLSX. A cobertura dos anexos não mede a precisão do classificador em outros bancos.

### Teste do LLM local em 21/12/2026

Ollama 0.40.25 no ARM64, CPU e Qwen 2.5 0.5B. O ensaio tests/check_llm.py usa apenas dados fictícios. O modelo indicou corretamente as três colunas em ordens distintas. Tempos de análise de uma rodada com o modelo carregado, sem incluir a confirmação do lote.

| Arquivo | Índices de data, descrição e valor a partir de zero | Tempo |
|---|---|---|
| CSV com saldo e canal | 2, 1, 0 | 4,54 s |
| XLSX | 0, 1, 2 | 3,97 s |
| PDF tabular de texto | 2, 0, 1 | 3,67 s |

Após confirmar as três prévias de R$ 12,30 com origens distintas, o relatório apresentou R$ 36,90 em três movimentos. Duas versões anteriores do prompt retornaram mapas incompletos, rejeitados antes da gravação. Os três exemplos não estimam a precisão em arquivos de outros emissores. O adaptador externo foi verificado com resposta HTTPS simulada, sem credenciais reais.
