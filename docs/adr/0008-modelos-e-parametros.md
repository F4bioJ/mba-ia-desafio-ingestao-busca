# ADR 0008: modelos e parâmetros do LLM

- **Status:** Aceito (2026-11-30)

## Contexto

O enunciado não fixa modelos. Ele pede para consultar a documentação oficial e escolher os mais leves e baratos de cada provedor. Os SDKs estão fixados nas versões do repositório base (ADR 0002), o que limita os modelos utilizáveis.

Os parâmetros aceitos variam por modelo, e a API não informa quais são:

- os modelos de raciocínio da OpenAI recusam `temperature` diferente do padrão. O teste com `gpt-6-luna` e `temperature=0` devolveu HTTP 400 ("Only the default (1) value is supported"). Eles aceitam `reasoning_effort`, que os modelos sem raciocínio recusam;
- no Gemini, a `temperature` é ignorada a partir da geração 3.5, e o Google avisa que gerações futuras vão devolver HTTP 400.

## Decisão

Modelos padrão, escolhidos pela documentação oficial consultada em **2026-11-30** e testados com chave real no mesmo dia:

| Provedor | Papel | Modelo | Dimensão | Motivo |
|---|---|---|---|---|
| OpenAI | embedding | `text-embedding-3-small` | 1536 | O mais barato, sem aviso de descontinuação. |
| OpenAI | chat | `gpt-6-luna` | | O chat mais barato não descontinuado e compatível com Chat Completions. `gpt-5-nano` e `gpt-5-mini` têm desligamento marcado para 11/12/2026, e `gpt-4o-mini` e `gpt-4.1-mini` estão descontinuados. |
| Gemini | embedding | `models/gemini-embedding-001` | 3072 | Estável, aceita `task_type`. O `models/embedding-001` do `.env.example` original foi desligado e devolve 404. |
| Gemini | chat | `gemini-3.5-flash-lite` | | O Flash-Lite estável indicado para projetos novos, com free tier. Testado pelo SDK 2.1.9 (`generateContent` v1beta). |

Todos podem ser trocados no `.env` (ADR 0001).

**Parâmetros: só vai para o modelo o que o `.env` define.** Nada é deduzido do nome do modelo.

- **`LLM_TEMPERATURE`:** vazia, não é enviada e o modelo usa o padrão dele. Preenchida, é enviada a qualquer modelo, dos dois provedores.
- **`OPENAI_REASONING_EFFORT`** (`none`, `minimal`, `low`, `medium`, `high`, `xhigh` ou `max`): vazio, não é enviado. Preenchido, é enviado ao modelo da OpenAI. Nunca vai para o Gemini.
- O `.env.example` vem com a combinação certa para os modelos padrão: `LLM_TEMPERATURE` vazia e `OPENAI_REASONING_EFFORT=low`. O `low` deixa as respostas do `gpt-6-luna` mais rápidas, porque o esforço `medium` padrão não acrescenta nada a consultas diretas a uma tabela. Um teste confere que o `.env.example` gera parâmetros aceitos pelos dois modelos padrão.
- Os comentários do `.env.example` e o README dizem o que ajustar ao trocar de modelo: com um modelo sem raciocínio (como o `gpt-4o-mini`), esvaziar o `OPENAI_REASONING_EFFORT` e, se quiser respostas mais estáveis, preencher `LLM_TEMPERATURE=0`.
- **`task_type` do Gemini:** o SDK 2.1.9 já usa `RETRIEVAL_DOCUMENT` na ingestão e `RETRIEVAL_QUERY` na pergunta. Nada a configurar.

## Alternativas consideradas

- **Decidir pelo nome do modelo.** Foi a primeira versão: uma regex (`o\d`, `gpt-5`, `gpt-6` e Gemini a partir da 3.5) omitia a `temperature` e mandava `reasoning_effort` aos modelos de raciocínio. Errava com variantes sem raciocínio que seguem o mesmo prefixo (como o `gpt-5-chat-latest`), que receberiam `reasoning_effort`, e com prefixos futuros (`gpt-7`), que receberiam `temperature=0`. Os dois casos dariam HTTP 400.
- **Tentativa e erro** (mandar os parâmetros e, em HTTP 400, repetir sem eles). Depende do texto do erro de cada provedor e dobra as chamadas quando falha.
- **Enviar `temperature=0` sempre.** Quebra com o `gpt-6-luna`.
- **`gemini-embedding-2`.** Não aceita o campo `task_type`, que o SDK 2.1.9 sempre envia. Exigiria atualizar o SDK.
- **`gpt-5-nano` ou `gpt-4o-mini` como padrão.** Mais conhecidos, mas com desligamento marcado ou já descontinuados.
- **`gemini-3.1-flash-lite`.** Era o plano B caso o `gemini-3.5-flash-lite` não funcionasse pelo SDK fixado. Não foi preciso.

## Consequências

- O comportamento não depende de adivinhar o modelo: quem troca o modelo ajusta as duas variáveis junto. Uma combinação errada aparece na primeira pergunta como erro do provedor, que nomeia o parâmetro recusado (por exemplo, `'temperature' does not support 0.0 with this model`), e o chat continua no ar.
- Sem `OPENAI_REASONING_EFFORT`, o `gpt-6-luna` usa o esforço padrão (`medium`). Funciona, mas é um pouco mais lento: na validação, 1,1 a 3,9 s por resposta, contra 1,1 a 1,8 s com `low`.
- As respostas do `gpt-6-luna` não são determinísticas, porque ele só aceita a `temperature` padrão. Nos testes, o conteúdo se manteve, mas a forma varia ("R$ 10.000.000,00" ou "O faturamento foi de R$ 10.000.000,00"). Por isso, nas perguntas sobre o PDF, o validador confere o valor, e não a frase inteira.
- Numa das execuções, o `gpt-6-luna` respondeu em inglês ("Grão Transporte S.A. was founded in 1931."). O prompt do enunciado não define o idioma e não pode ser alterado.
- O `ChatGoogleGenerativeAI` 2.1.9 envia uma `temperature` padrão (0.7) mesmo quando o `.env` não a define. Hoje o `gemini-3.5-flash-lite` a ignora. Se um modelo futuro passar a recusá-la, será preciso atualizar o SDK.
- Os nomes de modelos mudam com frequência. A tabela acima vale para a data da consulta.
