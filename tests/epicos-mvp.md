# ChatTune · Evidências dos épicos do MVP

Na consulta ao Jira de 23/12/2026, todos os 13 itens diretamente vinculados aos seis épicos estavam em **Done**. O proprietário aprovou a [homologação integrada da CTUNE-18](CTUNE-18.md) na mesma data. A matriz abaixo corresponde ao CA-1 dos épicos e à versão do MVP homologada. A CTUNE-59 é uma entrega posterior.

| Épico | Filhos concluídos | Evidência de integração e resultado |
| --- | --- | --- |
| [CTUNE-1](https://geniaitech.atlassian.net/browse/CTUNE-1) · Fundação | 7 e 9 | [Valores e competência](test_valores.py) e [auditoria](test_auditoria.py). A reversão restaurou R$ 100 e preservou o histórico de confirmação, edição e reversão. |
| [CTUNE-2](https://geniaitech.atlassian.net/browse/CTUNE-2) · Entrada avulsa | 10 e 11 | [Entrada rápida](test_entrada_rapida.py) e [duplicidades](test_avulsa.py). Repetir a reversão manteve uma despesa de R$ 35. Uma revisão desatualizada foi recusada. |
| [CTUNE-3](https://geniaitech.atlassian.net/browse/CTUNE-3) · Interface e relatório | 17, 18 e 19 | [SSE](CTUNE-17.md), [medições](medicoes-CTUNE-18.json) e [relatório](../CTUNE-19.md). P95 de 70,36 ms para o primeiro progresso e 152,97 ms para a entrada Pix. A mudança de ciclo contabilizou a cobrança uma vez. |
| [CTUNE-4](https://geniaitech.atlassian.net/browse/CTUNE-4) · Transferências e pagamentos | 13 e 14 | [Pagamentos](../CTUNE-13.md) e [transferências](../CTUNE-14.md). Dois pagamentos de R$ 400 ficaram fora das despesas. A tarifa de R$ 5 saiu do total após desvinculação. |
| [CTUNE-5](https://geniaitech.atlassian.net/browse/CTUNE-5) · Importação e privacidade | 15 e 16 | [Minimização](CTUNE-39.md) e [revisão de lotes](test_revisao.py). Somente a descrição permitida chegou ao transporte simulado. O reenvio preservou 39 registros e uma pendência. O original foi descartado. |
| [CTUNE-6](https://geniaitech.atlassian.net/browse/CTUNE-6) · Parcelamento | 8 e 12 | [Distribuição](test_parcelas.py) e [edição](test_edicao_parcelas.py). As parcelas somaram R$ 100 após a virada do ano. A edição preservou a parcela vinculada de R$ 101. |

O aceite técnico dos filhos está documentado. O status dos épicos no Jira é independente desta consolidação.
