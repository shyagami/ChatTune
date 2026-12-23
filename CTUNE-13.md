# CTUNE-13 · Pagamentos de fatura

## Como registrar

1. Abra **Pagamentos de fatura** na página de importação. Confirme data, valor e os apelidos da conta e do cartão. Guarde o número do pagamento para identificar lançamentos iguais.
2. Na revisão do extrato, selecione o pagamento pela opção **Vincular**. Repita na revisão do crédito da fatura. Os documentos podem chegar em qualquer ordem.
3. Em **Associar ou corrigir fatura**, confirme os apelidos e a competência que foi paga. A competência do documento onde o crédito aparece pode ser diferente. A associação também pode ser feita antes da chegada dos documentos.

Para começar pela importação, classifique a linha como pagamento de fatura. Use o registro criado para completar a associação. A lista mostra os lados já vinculados. A identificação das contas usa os mesmos hashes dos documentos.

## Regras

- A revisão oferece candidatos com valor exato, identidade compatível do lado conhecido e data até três dias corridos antes ou depois do pagamento, conforme D03. Somente uma escolha explícita vincula. Fora dessa janela a interface não oferece vínculo.
- Um pagamento aceita uma saída e um crédito. A confirmação revalida os candidatos na transação. Duas linhas disputando o mesmo lado invalidam todo o lote. Reenviar o mesmo pedido manual mantém um único registro.
- A fatura é identificada pelo cartão e pela competência confirmada. A associação pode ser corrigida sem alterar a data do pagamento. A auditoria local registra cada estado.
- Pagamentos anteriores à criação da tabela de vínculos continuam excluídos dos totais. A tela não reconstrói automaticamente os lados de registros antigos sem identificação do tipo de documento.

## Aceite local em 23/12/2026

Os cenários de `tests/test_pagamentos.py` usam dados fictícios.

| Card | Cenário | Resultado observado |
| --- | --- | --- |
| CTUNE-50 | Confirmar R$ 400 em 31/01, Banco e Azul sem competência de fatura | Um registro pendente. Reenvio idêntico preservou o registro. Identidades divergentes foram recusadas. |
| CTUNE-51 | Importar crédito e débito em lotes separados em 01/02 | Ambos os lados vinculados ao mesmo número. A ordem inversa também funcionou. |
| CTUNE-48 | Dois pagamentos de R$ 400 com a mesma data, cartão e fatura | Dois pagamentos, quatro vínculos e nenhuma receita ou despesa em janeiro e fevereiro. Em cenário separado, uma compra de R$ 123,45 permaneceu como única despesa. |

No Chromium local, o fluxo de cadastro, associação, importação de extrato e crédito e conferência dos totais foi exercitado com larguras de 390, 800 e 1366 pixels.
