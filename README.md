# ChatTune
An intent-driven personal finance app replacing static menus with a single natural-language and file-drop interface. It separates AI interpretation from deterministic execution: an LLM parses messy inputs into typed contracts, while pure scripts handle math, rules, and ledger storage—dynamically streaming only the minimal UI card needed per action.

## Importação de documentos financeiros

O [contrato JSON v1](documento.schema.json) e a [fatura fictícia](documento.exemplo.json) descrevem o formato interno comum de fatura e extrato. Instale as dependências de `requirements-importacao.txt` no ambiente do projeto. Para obter uma prévia sem gravar:

```python
from pathlib import Path
from arquivos import documento

previa = documento(Path("fatura.csv").read_bytes(), "fatura", "Cartão principal", "2026-11")
```

Use `extrato` para uma conta. A competência de um extrato vem da data de cada movimento. O apelido identifica a mesma origem ao comparar formatos. Os valores são inteiros em centavos de BRL. Compras e saídas são negativas. Créditos e entradas são positivos. Um crédito no cartão pode ser pagamento ou estorno e requer revisão. O campo resumoFatura fica nulo quando o leitor não consegue obter os totais declarados. Para o layout Nubank suportado, o total a pagar deve coincidir com o saldo anterior menos a soma dos movimentos normalizados. A parcela só é identificada por indicação explícita na descrição.

### Interpretação e limites

Os leitores de CSV, XLSX, OFX e PDF extraem dados localmente. Em tabelas com títulos desconhecidos, o classificador em [interpretador.py](interpretador.py) tenta localizar data, descrição e valor. Colunas inferidas exigem confirmação explícita no cliente e no servidor. Se não houver correspondência única, a leitura é interrompida. Novos layouts de PDF ainda exigem um leitor compatível.

O modelo de vizinho mais próximo usa palavras e trigramas de caracteres ponderados por frequência inversa em exemplos sintéticos. A similaridade mínima é 0,63 para colunas e 0,65 para natureza, com margem mínima de 0,12 entre classes. São parâmetros iniciais de similaridade, sem calibração probabilística. O campo naturezaSugerida pode ficar nulo. Divergências exigem revisão.

A resposta JSON é validada em memória com JSON Schema e comparada às evidências locais antes de iniciar a revisão do lote. Nenhuma sugestão autoriza gravação. Descrições podem conter dados pessoais. Mantenha o JSON real local, fora de logs e do Git. Nenhum serviço externo participa deste fluxo. Consulte [D03](D03.md) e [D04](D04.md).

### LLM local para layouts desconhecidos

O modo opcional **Interpretar tabela desconhecida com LLM local** funciona com CSV, XLSX de uma aba e PDF de texto com cabeçalho na primeira linha, colunas alinhadas e um movimento por linha. Para OFX, arquivos protegidos, imagens e layouts com várias seções use o fluxo normal. A opção requer um servidor Ollama local.

Neste ambiente ARM64, o executável e as bibliotecas de CPU ficam em `.privado/llm/bin` e `.privado/llm/lib`. Em outra instalação, extraia o pacote apropriado do [Ollama](https://ollama.com/download/linux) em `.privado/llm`. Inicie com `sh llm-local.sh serve`. Na primeira utilização, execute `sh llm-local.sh pull` em outro terminal para obter o modelo. O script usa a interface de loopback, desliga a nuvem e mantém os pesos fora do Git. Para verificar a instalação use `python3 -B tests/check_llm.py` com as dependências do projeto.

A análise em `/layout` ocorre antes do lote SSE. O servidor perfila os tipos localmente e envia ao [Qwen 2.5 0.5B](https://ollama.com/library/qwen2.5:0.5b) nomes de colunas candidatos agrupados por função. As células das movimentações ficam fora do prompt. O modelo escolhe títulos com [saída estruturada](https://docs.ollama.com/capabilities/structured-outputs). O cliente reenvia o arquivo ao ChatTune com os índices sugeridos. O servidor verifica os tipos de todas as linhas, monta o JSON v1 e exige conferência humana. Essa etapa adicional não entra na medição de latência SSE. Um modelo pequeno pode confundir colunas do mesmo tipo. Revise o resultado, em especial tabelas com mais de uma data ou valor.

### Categorização externa opcional

`documentos.llm_externo` é um adaptador HTTPS compatível com `/v1/chat/completions` para uso como transporte de `preparar_documento`. Permanece desativado por padrão. Exige host, modelo, chave, lista independente de nomes comerciais verificados e categorias permitidas configurados pelo servidor. Use um segredo de ambiente, sem gravá-lo no repositório. O único campo do documento admitido no pedido é a descrição comercial verificada pela D04. Uma resposta desconhecida, redirecionamento ou falha exige revisão. O adaptador não recebe documentos completos nem substitui o interpretador local quando este falha.

## Empréstimos e dívidas ativas

Manter a classificação **Empréstimo** nas entradas de recursos que deverão ser devolvidos. Essas entradas ficam fora das receitas. A classificação por si só não cria uma dívida nem define vencimentos.

Abra **Dívidas** em `/dividas` para consultar entradas confirmadas, inclusive anteriores à instalação do módulo. Cada entrada pode ser vinculada uma vez. Use **Vincular a contrato existente** para outra liberação do mesmo contrato. O vínculo conserva a chave, o valor líquido, a data e a origem disponível.

Para criar um contrato, confira o principal contratado e descreva as condições acordadas. O histórico registra pagamentos efetivos com amortização, juros e encargos informados separadamente. O principal em aberto corresponde ao principal confirmado menos as amortizações. Não há projeção automática de juros, cálculo de liquidação ou alteração do relatório mensal pelo registro auxiliar. Veja [cenários da CTUNE-59](tests/CTUNE-59.md).
