# CTUNE-19 · Relatório mensal por competência

Na página inicial, abra **Relatório mensal**, escolha a competência e pressione **Consultar mês**. A consulta começa no mês local do navegador. O servidor usa a competência gravada em cada lançamento ativo. O cartão mostra receitas e despesas em reais e identifica as parcelas provisórias que já compõem as despesas.

Na revisão de uma fatura, escolha uma parcela e pressione **Conferir no relatório mensal**. A comparação mostra o mês e o valor registrados ao lado do mês e do valor da cobrança selecionada. Somente a confirmação altera o livro. O relatório aberto separadamente exibe os dados gravados, sem presumir qual vínculo o usuário pretende confirmar.

O sistema oferece parcelas livres da mesma competência. Para uma mudança de ciclo, também oferece parcelas do mês anterior ou seguinte quando o nome normalizado da compra aparece na descrição da cobrança. Essa escolha limita sugestões de outros meses. O usuário precisa confirmar a parcela. A consulta rejeita uma revisão expirada ou uma parcela que mudou desde a importação.

## Evidência local de 23/12/2026

Os testes usam dados fictícios e somam as entradas e despesas esperadas independentemente da consulta ao livro.

| Critério | Resultado esperado e observado |
| --- | --- |
| CA-1 · Totais | Junho registrou R$ 2.000 em receitas e R$ 12,34 em despesas. O pagamento parcial de R$ 400 e a transferência entre contas ficaram fora dos totais. Confirmar R$ 5 de tarifa elevou a despesa a R$ 17,34. Desvincular restaurou R$ 12,34. |
| CA-2 · Divergência | A prévia exibiu R$ 100 registrados em junho e R$ 101 em revisão para julho. Junho permaneceu em R$ 100 e julho em zero antes da confirmação. |
| CA-3 · Mudança de ciclo | Confirmar zerou junho e incluiu R$ 101 em julho uma vez. O reenvio reconheceu a linha. A reversão restaurou junho e zerou julho. Na virada do ano, janeiro preservou sua parcela de R$ 100 e recebeu R$ 101 da parcela escolhida de dezembro. |

O teste HTTP em `tests/check_sse.py` cobre seleção, prévia, confirmação, descarte da prévia e leitura das duas competências. O Chromium local exercitou importação de CSV, comparação e consulta dos dois meses em 390, 800 e 1366 pixels de largura.

Para repetir as verificações no diretório do aplicativo, execute `python3 -m unittest discover -s tests`, `python3 tests/check_upload.py` e `python3 tests/check_sse.py --concorrencia`. A medição opcional de desempenho usa outra execução com `--medir`.
