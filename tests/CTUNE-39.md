# CTUNE-39 · Privacidade e processamento progressivo

Verificação local em 23/12/2026 com dados sintéticos. O servidor HTTP recebeu lotes de 40 linhas CSV em loopback. Após cinco aquecimentos, foram medidos 100 lotes. O teste conferiu 40 eventos de linha em cada lote.

| Tempo medido no servidor | p95 | Máximo |
| --- | ---: | ---: |
| Primeiro evento de progresso após processar a primeira linha | 90,76 ms | 125,55 ms |
| Conclusão do lote | 129,54 ms | 203,26 ms |

A meta de 400 ms para o primeiro progresso foi atendida em todas as amostras. A medição não abrange latência de internet ou renderização no navegador. A suíte de integração passou nos 16 testes, incluindo concorrência e medições.

Em `test_documentos.py`, o transporte simulado recebeu somente a descrição comercial verificada. Uma categoria conhecida foi resolvida localmente e uma descrição com identificação pessoal exigiu revisão. A verificação de ordem no adaptador de documentos confirmou o evento inicial antes da extração e a sequência das linhas.

Para reproduzir, execute `python3 -m unittest discover -s tests -p test_documentos.py` e `python3 tests/check_sse.py --concorrencia --medir`. A segunda execução escreve `medicoes-sse.json` ao lado do script. Na verificação acima, uma cópia do script com a raiz do projeto ajustada preservou a série histórica do repositório.

A D04 está documentada como aprovada. A validação técnica não altera as decisões D02 e D06 citadas no Jira.
