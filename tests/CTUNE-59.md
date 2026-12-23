# CTUNE-59 · Empréstimos e pagamentos

## Decisões de implementação

A tela **Dívidas** consulta empréstimos ativos confirmados por chave de lançamento. O contrato pode receber várias liberações. A mesma entrada só pode ser vinculada uma vez. O apelido normalizado identifica um contrato na interface. A data, o valor recebido e a origem disponível continuam no lançamento original.

O usuário confirma o principal e descreve as condições antes de criar o contrato. O saldo exibido é o principal em aberto. O histórico registra as parcelas efetivamente pagas, com amortização, juros e encargos separados. Somente amortizações reduzem o principal. As condições ficam como texto de conferência. O módulo não estima juros em aberto, valor de liquidação ou vencimentos. Principal zerado não comprova a quitação de encargos.

O registro de pagamento é auxiliar. Ele não cria lançamentos no livro nem associa automaticamente débitos bancários. Uma nova referência representa um novo pagamento. Repetir a mesma referência e os mesmos dados devolve o resultado sem nova gravação. Os pagamentos aparecem em ordem de data, com o saldo após cada operação.

## Validação local em 23/12/2026

| Cenário fictício | Resultado esperado e observado |
| --- | --- |
| Abrir banco anterior ao módulo com crédito de R$ 950 | A entrada apareceu sem contrato, com chave, data, origem e valor preservados. Receitas em zero. |
| Criar contrato sem confirmação ou com dados divergentes | Operação recusada, sem gravação parcial. |
| Confirmar R$ 1.000 contratados sobre R$ 950 líquidos | Saldo inicial de R$ 1.000. Reimportar o mesmo extrato conservou um contrato e uma entrada. |
| Duas confirmações simultâneas sobre a mesma entrada | Apenas um vínculo e um contrato gravados. |
| Adicionar segunda liberação de R$ 50 ao mesmo contrato | Duas entradas vinculadas e principal mantido em R$ 1.000. |
| Pagar R$ 235, com R$ 200 de amortização, R$ 30 de juros e R$ 5 de encargos | Restaram R$ 800. Repetir o pedido manteve um pagamento. |
| Pagar R$ 810, sendo R$ 800 de amortização e R$ 10 de juros | Principal zerado, dois pagamentos preservados após reabrir o banco. |
| Informar soma divergente, valor negativo, pagamento futuro ou amortização excessiva | Histórico inalterado. |

A suíte passou em 118 testes unitários e 17 de integração. A medição opcional de latência ficou fora desta execução. No Chromium local, a importação, criação de contrato e os dois pagamentos passaram em 390, 800 e 1366 pixels de largura. A consulta mensal manteve a entrada fora das receitas.

Para repetir os testes no ambiente do aplicativo, execute `python3 -B -m unittest discover -s tests`, `python3 -B tests/check_upload.py` e `PYTHONPATH=.:tests:.privado/lib python3 -B tests/check_sse.py --concorrencia`. Os casos estão em [test_dividas.py](test_dividas.py) e [check_sse.py](check_sse.py).
