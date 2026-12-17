# CTUNE-17 — Cenários de aceite SSE

O catálogo foi confirmado. As propriedades e o protocolo final dependem de D02. A prévia local não transmite arquivos.

| Subtarefa | Procedimento | Resultado esperado |
|---|---|---|
| CTUNE-45 | Repetir para cada um dos cinco componentes aprovados com uma diretiva e propriedades válidas. | Os cinco identificadores têm contrato de propriedades e correspondência no catálogo. |
| CTUNE-52 | Usar a mesma entrada com duas respostas distintas do servidor. | A interface renderiza o componente selecionado pelo servidor em cada resposta. |
| CTUNE-52 | Iniciar um upload e reter a primeira resposta do servidor. | A interface já indica o envio antes de receber o primeiro evento. |
| CTUNE-53 | Emitir progresso em dois instantes e atrasar a resposta final. | Registrar cada progresso e a conclusão separadamente, com o mesmo início de referência. |
| CTUNE-53 | Simular progresso em 100 e 300 ms e conclusão em 900 ms. | A duração completa é 900 ms. Os registros de progresso continuam em 100 e 300 ms. |

Os tempos simulados são dados de teste, sem estabelecer metas de desempenho.

## Metas e limites da validação

O caso de 900 ms representa lote, não fast-path. Medir desde a recepção no servidor.
Primeiro progresso SSE em cerca de 400 ms e conclusão rápida abaixo de cerca de
200 ms são metas distintas. Não atrasar a conclusão rápida para emitir progresso.
Relógio simulado valida os cálculos. Ambiente, carga e agregação dependem de D06.
Para verificar manualmente o indicador, abrir tests/upload.html e escolher um arquivo fictício.
Esperado: “Preparando envio…” sem aguardar dados do servidor.

## Proposta D02 para revisão, sem aprovação ou implementação no transporte

Cada evento teria id SSE único por interação, tipo e dados JSON. Campos obrigatórios,
exceto os marcados com ?. Textos são strings, centavos são inteiros.

- progresso {mensagem: texto}
- linha {indice: inteiro, resumo: texto} para atualização incremental
- componente {nome: um dos cinco identificadores, props: objeto correspondente}
- fim {} ou erro {codigo: texto, mensagem: texto} encerram a interação.

| Nome aprovado | Propriedades propostas |
|---|---|
| SilentToast | mensagem: texto, referenciaDesfazer: texto |
| TransactionConfirmCard | faltantes: texto[], sugestoes: objeto com data? civil e centavos? inteiro, possivelDuplicidade: booleano |
| BatchReviewDrawer | linhas: lista de objetos com indice inteiro e resumo texto |
| GuardrailGateModal | motivo: texto, acao: texto |
| MonthlyReportCard | competencia: mês civil, receitas: centavos, despesas: centavos |

Manter sugestões na interação atual, sem exigir identificador de rascunho.
Proposta para desconhecidos ou inválidos: bloquear ações e indicar falha de validação.
Em desconexão, sinalizar interrupção, retomar pelo último id recebido e ignorar
repetições. Se não houver histórico, exigir nova tentativa explícita sem reenviar
automaticamente uma confirmação. Validar os cenários no transporte após aprovação.
