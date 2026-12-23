# CTUNE-18 · Homologação do MVP em 23/12/2026

**Resultado técnico** — 112 testes unitários e 17 de integração passaram, sem exclusões. O cliente também passou na simulação em Duktape. Três fluxos foram executados no Chromium em três larguras, com nove execuções bem-sucedidas. As metas de p95 foram atendidas. Uma entrada Pix chegou a 319,50 ms.

**Decisão de produto** — O proprietário aprovou a homologação do MVP em 23/12/2026, incluindo os resultados da CTUNE-18 e da CTUNE-54. A matriz da CTUNE-55 e as evidências da CTUNE-54 estão abaixo.

Aplicação na [revisão 224f45f](https://github.com/shyagami/ChatTune/commit/224f45f3fd2f75413f54e0878229da608602b6e1). Raspberry Pi 4 Model B Rev 1.5, aarch64, Python 3.13.5, SQLite temporário e HTTP em loopback. Os testes usam operações fictícias, com registros de latência sem documentos ou identificadores bancários. As medições cobrem o servidor local. A rede externa, o tempo de renderização e a inferência em produção ficam fora da série.

## CTUNE-55 · Matriz de regressão

| Card e teste em tests/ | Esperado | Obtido |
| --- | --- | --- |
| CTUNE-7 e 8 · test_parcelas.py, test_residuo_e_virada | Distribuir R$ 100 em três meses, preservando o total | Dezembro R$ 33,34, janeiro e fevereiro R$ 33,33 cada |
| CTUNE-9 · test_auditoria.py, test_ciclo | Preservar a sequência e o valor original | Confirmação, edição e reversão auditadas. R$ 100 restaurados |
| CTUNE-10 · test_entrada_rapida.py, test_apos_reabrir | Desfazer uma única vez mesmo reabrindo o livro | Duas despesas de R$ 35 passaram a uma. Repetir a reversão manteve R$ 35 |
| CTUNE-11 · test_avulsa.py, test_mesma e test_candidato_alterado | Evitar uma segunda despesa e rejeitar uma prévia desatualizada | Uma despesa de R$ 45,90. Candidato alterado recusado |
| CTUNE-12 · test_edicao_parcelas.py, test_ampliar_e_reduzir | Preservar a parcela vinculada nas duas edições | R$ 101 fixos, parcela removida fora do relatório, dois eventos auditados |
| CTUNE-15 · test_documentos.py, test_minimizacao | Encaminhar apenas descrição comercial verificada | Transporte simulado recebeu só a descrição permitida. Texto incerto permaneceu local |
| CTUNE-16 · test_revisao.py, test_39_de_40 | Confirmar 39 linhas, descartar o original e reconhecer reenvio | 39 registros, R$ 39, uma pendência e original fechado nas duas passagens |
| CTUNE-16 · test_confirmacao_em_curso_ao_expirar | Concluir atomicamente a confirmação iniciada antes do limite de 24 h | Original fechado, uma despesa de R$ 45,90 mesmo após repetir a confirmação |
| CTUNE-16 · test_expiracao_em_curso_ao_confirmar | Bloquear confirmação quando o descarte começa primeiro | TimeoutError, original fechado, zero registros |
| CTUNE-17 · check_sse.py, test_concorrencia | Evitar gravações repetidas em quatro solicitações simultâneas | Uma gravação e três revisões com IDs distintos. Quatro repetições do mesmo ID mantiveram um registro |
| CTUNE-17 · check_sse.py, test_inatividade_mvp | Aplicar o prazo de 1.000 ms de inatividade somente quando falta progresso | Pausa de 1,15 s produziu CTUNE_LATENCY_TIMEOUT sem gravação. Lote com progresso por mais de 1 s terminou |
| CTUNE-14 · test_relatorio.py, test_tarifa_pagamento_e_reversao | Contar apenas a tarifa e retirá-la ao desvincular | Despesas de R$ 12,34 passaram a R$ 17,34 e voltaram a R$ 12,34 |
| CTUNE-13 · test_pagamentos.py, test_dois_pagamentos_mesma_fatura | Conciliar dois pagamentos iguais em dois lotes | Dois pagamentos de R$ 400, quatro vínculos, zero receita e despesa |
| CTUNE-19 · check_sse.py, test_relatorio_mudanca_de_ciclo | Preservar o provisório até a confirmação e trocar a competência uma vez | R$ 100 em junho durante a revisão. Após confirmar, zero em junho e R$ 101 em julho |

## CTUNE-54 · Evidências no navegador

No Chromium headless local, repetir cada fluxo em 390 × 844, 800 × 1280 e 1366 × 768. Em todas as larguras, os três fluxos chegaram ao resultado esperado sem rolagem horizontal nas telas verificadas.

1. **Pagamentos** — Registrar R$ 400, associar a fatura e importar a saída e o crédito separadamente. Um pagamento apareceu com os dois lados vinculados e sem despesa.
2. **Transferências** — Importar saída de R$ 500 e entrada de R$ 495 entre contas próprias. Confirmar a diferença gerou uma tarifa de R$ 5. Desvincular zerou a despesa.
3. **Relatório** — Com uma parcela de R$ 100 em junho, revisar uma cobrança de R$ 101 em julho. A comparação exibiu ambos os valores. A consulta mensal após a confirmação mostrou zero e R$ 101, respectivamente.

## CTUNE-54 · Latência no servidor

Seguindo [o roteiro da CTUNE-17](CTUNE-17.md), cada cenário teve cinco aquecimentos excluídos e 100 requisições sequenciais. O p95 é o 95º valor ordenado. O teste com quatro requisições concorrentes é separado. Os [tempos individuais](medicoes-CTUNE-18.json) estão em milissegundos.

| Operação | p50 | p95 | Máximo | Critério |
| --- | ---: | ---: | ---: | --- |
| Primeiro progresso SSE do CSV de 40 linhas | 15,30 | 70,36 | 154,95 | p95 ≤ 400 ms atendido |
| Conclusão do CSV | 53,55 | 108,64 | 192,65 | Medição informativa |
| Conclusão do Pix conhecido | 17,69 | 152,97 | 319,50 | p95 < 200 ms atendido |

Dos 100 Pix, 99 terminaram abaixo de 200 ms. A amostra mais lenta merece acompanhamento. Os dados não identificam a causa. Cada CSV emitiu os 40 eventos de linha previstos.

## Reprodução

Na pasta do aplicativo, com as dependências do ambiente de homologação, execute os comandos abaixo. O último atualiza o arquivo de medições da CTUNE-18. As verificações no Chromium são separadas, conforme os passos acima.

```sh
python3 -B -m unittest discover -s tests
python3 -B tests/check_upload.py
PYTHONPATH=.:tests:.privado/lib python3 -B tests/check_sse.py --concorrencia --medir --ctune-18
```
