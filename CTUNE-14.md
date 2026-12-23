# CTUNE-14 · Encargos e conciliação

## Decisões de modelagem propostas

Uma parcela pertence a um evento de compra ou empréstimo. A fatura identifica a cobrança daquela parcela. Um parcelamento da própria fatura constitui uma operação de financiamento distinta. Preservar o evento original, o contrato, a parcela e a fatura de cobrança quando existirem. Suportar operações com ou sem juros, prazos, vencimento e data de pagamento. O atraso só gera previsão quando as condições aplicáveis forem conhecidas.

Separar a classificação econômica do sentido do lançamento. Manter quatro tipos distintos, com agrupamento visual em **Impostos e tarifas** e **Juros e multas**. Registrar a causa separadamente, como atraso, uso do crédito ou serviço. Um IOF por atraso continua sendo imposto.

## Como interpretar a evidência

- Uma linha efetivamente cobrada pode conter um encargo autônomo. Identificar por descrição e pelo tipo bancário, quando disponível.
- Uma memória de cálculo pode detalhar principal, juros e IOF já incluídos. Separar os componentes para análise e contabilizar o valor uma única vez. Conferir somente grandezas da mesma operação e período. Não somar o total do contrato à parcela mensal.
- Condições, taxas, exemplos e simulações de atraso são informativos. Não criam lançamentos. Um pagamento de acordo em atraso não discrimina por si só juros e multa.
- Guardar o total informado e a soma calculada. Qualquer diferença, inclusive de um centavo, fica explícita para revisão. Atribuir a causa somente quando houver evidência.
- Deduplicar as representações do mesmo evento em CSV, OFX, PDF e comprovantes antes de calcular os totais. Não inferir tarifa pelo nome de um favorecido.

## Cálculo e efeito no livro

Manter valores em centavos e taxas decimais com precisão explícita. Para recalcular um encargo contratual, obter base de incidência, taxa ou valor fixo, periodicidade, datas, carência, regime de juros, pagamentos intermediários e regra de arredondamento. Preservar a versão da regra e separar estimativa, valor cobrado e valor confirmado. Se faltarem dados, indicar o que falta. Não inferir percentuais padrão.

Na despesa confirmada, reconhecer cada encargo uma vez. Na restituição efetiva, propor receita conforme a convenção do produto, preservando referência ao encargo original e valor já restituído. Um crédito sem identificação exige revisão. Diferenciar restituição de correção de erro, cancelamento e simples desvinculação. A reversão técnica não cria receita. Restituições parciais e estornos de cartão continuam sujeitos à decisão específica da D01.

## Transferências entre contas próprias

Preservar saída e destino confirmados. Vincular a entrada posterior sem alterar a data principal por mera divergência de datas. Calcular saída menos entrada. Uma diferença positiva exige revisão e confronto com tarifas já lançadas. Uma diferença negativa também exige revisão. Com valores iguais ainda é preciso comprovar o vínculo.

No exemplo fictício do card, saída de R$ 500 e entrada de R$ 495 permitem propor R$ 5 de tarifa. Só após confirmação, contabilizar R$ 495 como transferência interna e R$ 5 como despesa na origem. Se houver tarifa explícita correspondente, reutilizar o registro. Desfazer o vínculo deve restaurar os R$ 500 originais, desfazer apenas a tarifa gerada pelo vínculo, liberar a entrada e auditar a mudança.

## Estado do protótipo

A importação identifica indícios de encargos nas descrições. Para conciliar contas próprias, classifique as duas linhas como transferências na revisão e abra `/transferencias`. Confirme o apelido da conta de destino e selecione a entrada. Cada entrada só pode ser vinculada a uma saída por vez.

Para diferenças positivas, o sistema procura tarifas disponíveis de mesmo valor na conta de origem até três dias antes ou depois da saída. Se houver candidatas, confira qual corresponde à operação. Sem candidatas, é possível confirmar a criação da tarifa. Se a entrada superar a saída, o vínculo fica bloqueado para revisão.

O sistema registra as alterações em `auditoria_transferencias`. Desvincular libera a entrada e preserva tarifas importadas. Se a tarifa gerada tiver sido editada, a reversão fica bloqueada. Para substituir uma tarifa gerada pela linha do extrato, desvincule, reimporte o extrato e refaça o vínculo selecionando a tarifa importada.

## Prévia contratual complementar

Em Transferências, abra **Conferir encargos por atraso** em `/encargos`. Informe a versão da regra e as condições de um único encargo. O cálculo usa frações exatas e arredonda uma vez ao final. A diferença corresponde ao valor cobrado menos a estimativa. O resultado inclui a versão informada e não persiste no livro. Confirmar uma cobrança continua sendo uma decisão separada na importação.

- A contagem começa no dia seguinte ao vencimento acrescido da carência, sem retroatividade. Inclui o dia final enquanto houver principal em aberto. Informe zero quando o contrato não prevê carência.
- O valor fixo incide uma vez e o percentual único usa o saldo no início da incidência. Juros simples são proporcionais aos dias corridos do período informado.
- Em juros compostos, cada intervalo com saldo precisa conter períodos completos. O limite da prévia é de 36.600 dias de incidência. Pagamentos abatem somente o principal ao fim do dia. Juros capitalizados continuam na base enquanto houver principal em aberto.
- Não use a prévia para dias úteis, meses de duração variável, amortização de juros, arredondamento intermediário ou taxas variáveis. A versão da regra é informada manualmente. A ferramenta não extrai nem valida cláusulas do documento.

## Evidências locais de 23/12/2026

Cenários fictícios executados com o livro temporário em `tests/test_transferencias.py`. A decisão de identidade e revisão está documentada em [D03](D03.md).

| Critério | Cenário e resultado esperado | Obtido |
| --- | --- | --- |
| CA-1 | Confirmar Reserva na saída de 31/01/2001 e vincular R$ 500 recebidos em outro lote em 02/02 | A saída manteve 31/01, a entrada manteve 02/02 e nenhuma despesa foi gerada. |
| CA-2 | Comparar saída de R$ 500 com entrada de R$ 495 e exigir confirmação da tarifa | Sem confirmação, nenhuma despesa. Após confirmar, R$ 495 internos e uma despesa de R$ 5 em janeiro, sem receita em fevereiro. |
| CA-3 | Desvincular a entrada e retirar a tarifa gerada | Saída de R$ 500 preservada com destino, entrada disponível, despesa zerada e três eventos auditados. Tarifa importada em cenário separado permaneceu no livro. |

O teste de disputa pela mesma entrada confirmou que uma segunda saída só consegue vinculá-la após a liberação. O Chromium local executou importação, vínculo, reversão e conferência de R$ 1,01 cobrados contra R$ 1,00 estimado nas larguras de 390, 800 e 1366 pixels.

Para repetir as verificações automatizadas na pasta do aplicativo, execute `python3 -m unittest discover -s tests`, `python3 tests/check_upload.py` e `python3 tests/check_sse.py --concorrencia`. A medição de desempenho é opcional e separada.
