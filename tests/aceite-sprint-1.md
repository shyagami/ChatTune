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
- Os recibos de repetição são mantidos em memória durante a execução do servidor. Falta validar recuperação após reinício e cruzamento PDF/CSV. A revisão de regras futuras da CTUNE-32 segue pendente.
