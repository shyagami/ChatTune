# ChatTune • Conciliação de 18/12/2026

Consulta dos 58 itens do Jira e comparação com a árvore local de ChatTune/app em 09a995a, incluindo 11 arquivos modificados e 5 novos antes deste relatório. Os resultados não representam somente o commit. Nenhum status foi alterado.

## Plano original

A consulta de sprints abertas não retornou itens CTUNE. A numeração abaixo vem das descrições originais. A ordem dentro de cada sprint segue as dependências declaradas. Os números de dependências referem-se ao projeto CTUNE.

Prioridade sugerida para revisão de aceite ⇢ validar CTUNE-7, que libera CTUNE-9. Em paralelo, resolver D02 e D06 em CTUNE-17. Preservar os encerramentos por fase de CTUNE-15 e CTUNE-16 e acompanhar as quatro subtarefas abertas.

## Verificação local

- `python3 -B -m unittest discover -s tests` passou nos 33 testes.
- `python3 -B tests/check_upload.py` passou com eventos simulados.
- `python3 -B tests/check_documentos.py` passou usando dependências locais de /tmp/ctune-d04/root/usr e receptor HTTP em loopback. PDF digitalizado e JPEG sintéticos produziram uma chamada por formato somente com a descrição permitida. Texto pessoal adicional produziu zero chamadas. Sem modelo externo ou calibração em documentos reais.
- `git diff --check` passou. Evidência local não equivale a homologação.

## Épicos

- [CTUNE-1](https://geniaitech.atlassian.net/browse/CTUNE-1) [EPIC-01] Fundação de dados, competência e auditoria · To Do
- [CTUNE-2](https://geniaitech.atlassian.net/browse/CTUNE-2) [EPIC-02] Entrada avulsa e regras aprendidas · To Do
- [CTUNE-3](https://geniaitech.atlassian.net/browse/CTUNE-3) [EPIC-06] Interface e relatório mensal · To Do
- [CTUNE-4](https://geniaitech.atlassian.net/browse/CTUNE-4) [EPIC-05] Transferências, tarifas e pagamentos · To Do
- [CTUNE-5](https://geniaitech.atlassian.net/browse/CTUNE-5) [EPIC-04] Importação, deduplicação e privacidade · To Do
- [CTUNE-6](https://geniaitech.atlassian.net/browse/CTUNE-6) [EPIC-03] Compras parceladas · To Do

## Sprint 1

### [CTUNE-7](https://geniaitech.atlassian.net/browse/CTUNE-7) [HIST-101] Calcular competência e valores em BRL · In Progress

CTUNE-1 · Dependências declaradas —

Fechamento, centavos e troca de ciclo cobertos. Em test_troca_e_reenvio, junho zera e julho recebe 4590 centavos uma vez, com criação preservada. D01 aprovada em D01.md, apesar da descrição antiga.

| Subtarefa | Jira | Critério | Evidência ou lacuna |
|---|---|---|---|
| [CTUNE-20](https://geniaitech.atlassian.net/browse/CTUNE-20) | To Do | Dia do fechamento vai ao próximo ciclo; 31 em fevereiro usa 28/29; débito/Pix usa mês da operação | test_matriz cobre fechamento, fevereiro comum e bissexto, débito e Pix. |
| [CTUNE-21](https://geniaitech.atlassian.net/browse/CTUNE-21) | To Do | Validar centavos exatos e as três datas | test_valores.py e test_competencia.py cobrem centavos, data da operação, competência e criação. |
| [CTUNE-26](https://geniaitech.atlassian.net/browse/CTUNE-26) | To Do | Ciclo confirmado prevalece e o gasto aparece uma vez | test_troca_e_reenvio comprova uma ocorrência no ciclo confirmado. |

### [CTUNE-17](https://geniaitech.atlassian.net/browse/CTUNE-17) [HIST-601A] Estabelecer contrato SSE e catálogo fixo · In Progress

CTUNE-3 · Dependências declaradas —

Prévia local funcional. D02 precisa definir propriedades, erros e reconexão. D06 precisa definir ambiente, carga, amostras, percentil e tolerância. Ver tests/CTUNE-17.md.

| Subtarefa | Jira | Critério | Evidência ou lacuna |
|---|---|---|---|
| [CTUNE-45](https://geniaitech.atlassian.net/browse/CTUNE-45) | To Do | Cobrir os cinco componentes aprovados | Cinco componentes presentes. Propriedades tipadas dependem de D02. |
| [CTUNE-52](https://geniaitech.atlassian.net/browse/CTUNE-52) | To Do | Backend seleciona o componente; interface indica upload imediatamente | check_upload.py comprova indicador imediato e seleção dos cinco componentes em simulação. |
| [CTUNE-53](https://geniaitech.atlassian.net/browse/CTUNE-53) | To Do | Medir eventos de progresso e resposta completa separadamente | test_catalogo.py separa progresso e conclusão localmente. Falta validação D06. |

### [CTUNE-9](https://geniaitech.atlassian.net/browse/CTUNE-9) [HIST-102] Auditar correções e desfazer vínculos · To Do

CTUNE-1 · Dependências declaradas 7

test_auditoria.py cobre a reversão local. D03 ainda afeta identidade de linhas e confirmações concorrentes. Depende da CTUNE-7.

| Subtarefa | Jira | Critério | Evidência ou lacuna |
|---|---|---|---|
| [CTUNE-23](https://geniaitech.atlassian.net/browse/CTUNE-23) | To Do | Com vínculo, editar apenas categoria e descrição; restaurar valor, data e competência ao desfazer | test_ciclo bloqueia campos financeiros e restaura dados ao desfazer. |
| [CTUNE-24](https://geniaitech.atlassian.net/browse/CTUNE-24) | To Do | R$ 101 volta a R$ 100, preservando categoria e descrição editadas | test_ciclo restaura R$ 100 após R$ 101 e mantém categoria e descrição. |
| [CTUNE-25](https://geniaitech.atlassian.net/browse/CTUNE-25) | To Do | Guardar antes/depois, referência da importação e data | test_ciclo verifica antes e depois, envio e instante com fuso. |

## Sprint 2

### [CTUNE-8](https://geniaitech.atlassian.net/browse/CTUNE-8) [HIST-301] Distribuir parcelas e revisar valores divergentes · To Do

CTUNE-6 · Dependências declaradas 7, 9

Núcleo testado. Falta demonstrar a revisão na interface.

| Subtarefa | Jira | Critério | Evidência ou lacuna |
|---|---|---|---|
| [CTUNE-30](https://geniaitech.atlassian.net/browse/CTUNE-30) | To Do | R$ 100 permanece no mês enquanto R$ 101 estiver em revisão | test_divergencia_e_confirmacao mantém R$ 100 antes da confirmação. Falta demonstrar a tela. |
| [CTUNE-33](https://geniaitech.atlassian.net/browse/CTUNE-33) | To Do | Após vínculo, só a parcela confirmada muda; demais permanecem provisórias | test_divergencia_e_confirmacao altera só a primeira parcela após reenvio. |
| [CTUNE-35](https://geniaitech.atlassian.net/browse/CTUNE-35) | To Do | Resíduo inicial fica na primeira parcela | test_residuo_e_virada distribui 10000 em 3334, 3333 e 3333. |

### [CTUNE-11](https://geniaitech.atlassian.net/browse/CTUNE-11) [HIST-202] Revisar campos incertos e possíveis duplicados · To Do

CTUNE-2 · Dependências declaradas 7, 9

Revisão de lote não comprova entrada avulsa com regras aprendidas.

| Subtarefa | Jira | Critério | Evidência ou lacuna |
|---|---|---|---|
| [CTUNE-29](https://geniaitech.atlassian.net/browse/CTUNE-29) | To Do | Mostrar campos ausentes ou sugeridos e candidato a duplicado | Sem demonstração da escolha de duplicidade na entrada avulsa. |
| [CTUNE-31](https://geniaitech.atlassian.net/browse/CTUNE-31) | To Do | Fechar antes de confirmar não deixa rascunho incompleto | test_sem_rascunho cobre dados inválidos. Falta abandono pela interface. |
| [CTUNE-32](https://geniaitech.atlassian.net/browse/CTUNE-32) | To Do | Usuário escolhe mesma compra ou nova; corrigir categoria oferece atualizar/desativar regra apenas para lançamentos futuros | Componente catalogado. Falta decisão sobre regra futura integrada. |

### [CTUNE-10](https://geniaitech.atlassian.net/browse/CTUNE-10) [HIST-201] Gravar entradas conhecidas com opção de desfazer · To Do

CTUNE-2 · Dependências declaradas 7, 9, 11

Sem fluxo completo de gravação automática e desfazer.

| Subtarefa | Jira | Critério | Evidência ou lacuna |
|---|---|---|---|
| [CTUNE-22](https://geniaitech.atlassian.net/browse/CTUNE-22) | To Do | Entrada elegível mostra desfazer; ação reverte o lançamento | SilentToast no catálogo. Sem reversão integrada. |
| [CTUNE-27](https://geniaitech.atlassian.net/browse/CTUNE-27) | To Do | Exigir estabelecimento, total inequívoco, data e conta/cartão; sem teto | Sem teste de elegibilidade da regra ativa. |
| [CTUNE-28](https://geniaitech.atlassian.net/browse/CTUNE-28) | To Do | Medir resposta completa no servidor abaixo de cerca de 200 ms | Sem medição completa no servidor para a meta de 200 ms. |

## Sprint 3

### [CTUNE-15](https://geniaitech.atlassian.net/browse/CTUNE-15) [HIST-401] Processar arquivos e higienizar dados antes da IA · Done

CTUNE-5 · Dependências declaradas 17

Encerramento autorizado para a fase de identificação e revisão de estornos. D04 aprovada. Falta medir SSE no servidor e comprovar o fluxo completo de CSV.

| Subtarefa | Jira | Critério | Evidência ou lacuna |
|---|---|---|---|
| [CTUNE-37](https://geniaitech.atlassian.net/browse/CTUNE-37) | To Do | Remover dados pessoais/bancários antes de enviar conteúdo de PDF/foto | check_documentos.py comprova saída mínima nos dois formatos sintéticos. Limites em D04.md. |
| [CTUNE-39](https://geniaitech.atlassian.net/browse/CTUNE-39) | To Do | Validar progresso por SSE e primeiro evento em cerca de 400 ms no servidor | Privacidade reproduzida. Progresso simulado não comprova 400 ms no servidor. |
| [CTUNE-41](https://geniaitech.atlassian.net/browse/CTUNE-41) | Done | Processar OFX/CSV localmente e enviar apenas descrições desconhecidas higienizadas | OFX XML testado. CSV usa campos já extraídos. Falta demonstrar leitura integral e categorização de desconhecidos. |

### [CTUNE-16](https://geniaitech.atlassian.net/browse/CTUNE-16) [HIST-402] Confirmar linhas aceitas e descartar o original · Done

CTUNE-5 · Dependências declaradas 9, 8, 15

Mesmo encerramento por fase. Descarte e reenvio reproduzidos localmente. Resta demonstrar a pergunta única de competência.

| Subtarefa | Jira | Critério | Evidência ou lacuna |
|---|---|---|---|
| [CTUNE-38](https://geniaitech.atlassian.net/browse/CTUNE-38) | To Do | Descartar original imediatamente após sucesso mesmo com pendência; 24 h só antes de confirmar | test_abandono simula 86400 segundos. test_misto fecha o original após sucesso. Escopo em memória. |
| [CTUNE-42](https://geniaitech.atlassian.net/browse/CTUNE-42) | Done | Exibir sugestões sem alterar relatório e pedir competência uma vez se incerta | test_misto preserva totais antes da confirmação. O mês já vem informado. |
| [CTUNE-43](https://geniaitech.atlassian.net/browse/CTUNE-43) | Done | Confirmar linhas aceitas de forma atômica; repetição não duplica | test_conflito_apos_previa e test_duplo_clique cobrem atomicidade e repetição. |
| [CTUNE-44](https://geniaitech.atlassian.net/browse/CTUNE-44) | To Do | Em 40 linhas, confirmar 39, reenviar dentro de 24 h e reapresentar só a pendente sem duplicar | test_39_de_40 mantém 39 registros e uma pendência em reenvio imediato. As linhas confirmadas continuam identificadas na prévia. |

### [CTUNE-12](https://geniaitech.atlassian.net/browse/CTUNE-12) [HIST-302] Editar parcelamento preservando parcelas vinculadas · To Do

CTUNE-6 · Dependências declaradas 8, 16

Cálculo disponível. Faltam confirmação pela interface e auditoria da edição.

| Subtarefa | Jira | Critério | Evidência ou lacuna |
|---|---|---|---|
| [CTUNE-34](https://geniaitech.atlassian.net/browse/CTUNE-34) | To Do | Preservar vinculadas e colocar resíduo na primeira sem vínculo | test_previa_so_distribui_livres preserva vinculadas e rejeita totais incompatíveis. |
| [CTUNE-36](https://geniaitech.atlassian.net/browse/CTUNE-36) | To Do | Exibir prévia e sinalizar incompatibilidade antes da confirmação | Prévia numérica testada. Sem confirmação visual demonstrada. |
| [CTUNE-40](https://geniaitech.atlassian.net/browse/CTUNE-40) | To Do | Registrar alteração confirmada na auditoria | Sem trilha demonstrada para alteração do parcelamento. |

## Sprint 4

### [CTUNE-14](https://geniaitech.atlassian.net/browse/CTUNE-14) [HIST-501] Vincular transferências e reverter tarifas · To Do

CTUNE-4 · Dependências declaradas 9, 16

Sem evidência do ciclo de divisão e reversão de tarifa.

| Subtarefa | Jira | Critério | Evidência ou lacuna |
|---|---|---|---|
| [CTUNE-46](https://geniaitech.atlassian.net/browse/CTUNE-46) | To Do | R$ 500 de saída e R$ 495 de entrada exigem revisão; tarifa confirmada gera R$ 495 internos e R$ 5 de despesa | Sem evidência da divisão de R$ 500 em R$ 495 e R$ 5. |
| [CTUNE-47](https://geniaitech.atlassian.net/browse/CTUNE-47) | To Do | Criar com saída e destino confirmado; vincular entrada em outro lote; divergência só de data mantém data principal | Sem teste de associação dos lados em lotes distintos. |
| [CTUNE-49](https://geniaitech.atlassian.net/browse/CTUNE-49) | To Do | Desvincular entrada restaura R$ 500, remove tarifa, mantém saída, libera entrada e audita | Sem teste da restauração dos R$ 500 com remoção da tarifa. |

### [CTUNE-13](https://geniaitech.atlassian.net/browse/CTUNE-13) [HIST-502] Registrar e vincular pagamentos parciais de fatura · To Do

CTUNE-4 · Dependências declaradas 9, 16

Sem evidência de vínculo de pagamentos parciais em lotes distintos.

| Subtarefa | Jira | Critério | Evidência ou lacuna |
|---|---|---|---|
| [CTUNE-48](https://geniaitech.atlassian.net/browse/CTUNE-48) | To Do | Vários pagamentos na mesma fatura ficam fora de receitas e despesas | Exclusão nos totais coberta. Falta demonstrar vários pagamentos da mesma fatura. |
| [CTUNE-50](https://geniaitech.atlassian.net/browse/CTUNE-50) | To Do | Gravar com valor, origem e cartão confirmados; associação à fatura pendente | Sem demonstração de pagamento anterior à fatura. |
| [CTUNE-51](https://geniaitech.atlassian.net/browse/CTUNE-51) | To Do | Vincular os lados em lotes diferentes ao mesmo pagamento | Sem teste de ligação independente entre extrato e crédito. |

### [CTUNE-19](https://geniaitech.atlassian.net/browse/CTUNE-19) [HIST-601] Exibir relatório mensal por competência · To Do

CTUNE-3 · Dependências declaradas 7, 8, 16, 14, 13, 17

Agregação local disponível. Falta integrar a tela de relatório.

| Subtarefa | Jira | Critério | Evidência ou lacuna |
|---|---|---|---|
| [CTUNE-56](https://geniaitech.atlassian.net/browse/CTUNE-56) | To Do | Ao mudar ciclo, retirar do mês anterior e incluir uma vez no novo | test_troca_e_reenvio cobre o núcleo. Falta verificar a tela. |
| [CTUNE-57](https://geniaitech.atlassian.net/browse/CTUNE-57) | Done | Excluir transferências e pagamentos; incluir tarifa confirmada | test_persistencia_e_relatorio cobre exclusões e tarifa no agregado local. |
| [CTUNE-58](https://geniaitech.atlassian.net/browse/CTUNE-58) | To Do | Mostrar gasto provisório e sinalizar divergência pendente | MonthlyReportCard catalogado. Sem sinalização integrada da divergência. |

### [CTUNE-18](https://geniaitech.atlassian.net/browse/CTUNE-18) [HIST-602] Validar fluxos E2E e métricas do MVP · To Do

CTUNE-3 · Dependências declaradas 10, 11, 12, 19

Os testes isolados não demonstram o aceite E2E do MVP.

| Subtarefa | Jira | Critério | Evidência ou lacuna |
|---|---|---|---|
| [CTUNE-54](https://geniaitech.atlassian.net/browse/CTUNE-54) | To Do | Registrar tempos no servidor e resultados de critérios críticos | Sem série de medições do servidor conforme D06. |
| [CTUNE-55](https://geniaitech.atlassian.net/browse/CTUNE-55) | To Do | Cobrir descarte, reenvio, reversões e duplicidades | Há testes de descarte, reversão e duplicidade. Falta matriz E2E integrada. |
