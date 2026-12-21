# CTUNE-17 — Cenários de aceite SSE

O catálogo e o contrato seguem D02. O servidor SSE de teste usa loopback e SQLite temporário. A homologação do PDF na VPN usa HTTPS com resposta JSON separada.

| Subtarefa | Procedimento | Resultado esperado |
|---|---|---|
| CTUNE-45 | Repetir para cada um dos cinco componentes aprovados com uma diretiva e propriedades válidas. | Os cinco identificadores têm contrato de propriedades e correspondência no catálogo. |
| CTUNE-52 | Usar a mesma entrada com duas respostas distintas do servidor. | A interface renderiza o componente selecionado pelo servidor em cada resposta. |
| CTUNE-52 | Iniciar um upload e reter a primeira resposta do servidor. | A interface já indica o envio antes de receber o primeiro evento. |
| CTUNE-53 | Emitir progresso em dois instantes e atrasar a resposta final. | Registrar cada progresso e a conclusão separadamente, com o mesmo início de referência. |
| CTUNE-53 | Simular progresso em 100 e 300 ms e conclusão em 900 ms. | A duração completa é 900 ms. Os registros de progresso continuam em 100 e 300 ms. |

Os tempos simulados são dados de teste, sem estabelecer metas de desempenho.

## D02 — Eventos e recuperação

O esquema compartilhado fica em [contrato.json](../contrato.json). O sufixo
`?` marca um campo opcional e o prefixo `*` indica uma lista. Cada bloco
SSE contém `event` e `data` com JSON. O cliente valida antes de renderizar.

- `processing_status` traz etapa e mensagem. `linha` traz loteId e linha.
- `componente` traz nome e props. O servidor escolhe um dos cinco componentes.
  TransactionConfirmCard usa interacaoId e não requer rascunho persistido.
- `fim` com objeto vazio encerra o sucesso. `erro` traz codigo, mensagem e
  referenciaRastreio correspondente ao log sem conteúdo financeiro.

Ao receber dados inválidos ou perder a conexão antes do terminal, bloquear
ações e consultar `GET /estado/{id}`. Manter as linhas da revisão e oferecer
nova consulta quando necessário. Para entrada avulsa sem resultado conhecido,
orientar a conferir o histórico. Não reproduzir eventos, reenviar a entrada
ou repetir a confirmação automaticamente.

## Execução no Raspberry Pi

- `python3 -B tests/check_upload.py` executa cliente.js em Duktape com DOM e transporte simulados.
- `python3 -B tests/check_sse.py` usa HTTP real. O teste de integração entrega
  capturas do servidor ao mesmo cliente em fragmentos de 37 caracteres.
  O DOM e XMLHttpRequest continuam simulados. Não há navegador nessa execução.
- `python3 -B tests/check_sse.py --medir` registra em medicoes-sse.json cinco
  aquecimentos separados e 100 medições por cenário, uma requisição por vez.
  Após D03, as datas das despesas Pix ficam separadas por quatro dias para medir
  a gravação sem candidatos. As medições anteriores não cobrem essa mudança.
  O p95 é a 95ª observação ordenada das medições. Desde o início da leitura
  HTTP, o primeiro progresso do CSV de 40 linhas deve ter p95 ≤ 400 ms e a
  conclusão da entrada avulsa conhecida deve ter p95 < 200 ms.
- `--concorrencia` habilita um teste separado com quatro requisições simultâneas
  em cada rodada. Pela D03, quatro IDs distintos com a mesma despesa Pix
  geram uma gravação e três revisões. Repetir o mesmo ID e os mesmos dados
  devolve o resultado da interação sem nova gravação.
  O servidor serializa as operações. Os tempos deste teste não entram no p95.

## D06 — Inatividade do lote aprovada em 19/12/2026

O prazo padrão de 1.000 ms começa na leitura da requisição e reinicia
a cada linha processada. Comentários SSE de manutenção não renovam o prazo.
A interrupção emite erro terminal `CTUNE_LATENCY_TIMEOUT`. As metas de p95
permanecem independentes. O prazo de 120 ms é exclusivo do teste de falha.

Execute `python3 -B tests/check_sse.py` para verificar a interrupção após
uma pausa de 1,15 s e o sucesso de um lote com avanços a cada 400 ms
durante mais de 1 s.
