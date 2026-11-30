# ADR 0008: modelos e parâmetros do LLM

- **Status:** Aceito (2026-11-30)

## Contexto

O enunciado não fixa modelos. Ele pede para consultar a documentação oficial e escolher os mais leves e baratos de cada provedor. Os SDKs estão fixados nas versões do repositório base (ADR 0002), o que limita os modelos e parâmetros utilizáveis.

## Decisão

Modelos padrão, escolhidos pela documentação oficial consultada em **2026-11-30** e testados com chave real no mesmo dia:

| Provedor | Papel | Modelo | Dimensão | Motivo |
|---|---|---|---|---|
| OpenAI | embedding | `text-embedding-3-small` | 1536 | O mais barato, sem aviso de descontinuação. |
| OpenAI | chat | `gpt-6-luna` | | O chat mais barato não descontinuado e compatível com Chat Completions. `gpt-5-nano` e `gpt-5-mini` têm desligamento marcado para 11/12/2026, e `gpt-4o-mini` e `gpt-4.1-mini` estão descontinuados. |
| Gemini | embedding | `models/gemini-embedding-001` | 3072 | Estável, aceita `task_type`. O `models/embedding-001` do `.env.example` original foi desligado e devolve 404. |
| Gemini | chat | `gemini-3.5-flash-lite` | | O Flash-Lite estável indicado para projetos novos, com free tier. Testado pelo SDK 2.1.9 (`generateContent` v1beta). |

Todos podem ser trocados no `.env` (ADR 0001).

Parâmetros:

- **`temperature`:** `LLM_TEMPERATURE`, padrão `0`, enviada **só aos modelos que a aceitam** (`accepts_temperature()`).
  - Os modelos de raciocínio da OpenAI (`o*`, `gpt-5*`, `gpt-6*`) recusam valores diferentes do padrão. O teste com `gpt-6-luna` e `temperature=0` devolveu HTTP 400 ("Only the default (1) value is supported"). Para eles, o parâmetro é omitido.
  - No Gemini, a `temperature` é ignorada a partir da geração 3.5, e o Google avisa que gerações futuras vão devolver HTTP 400. Para esses modelos, o código também não a define.
- **`OPENAI_REASONING_EFFORT`:** padrão `low`, enviado só aos modelos de raciocínio da OpenAI. Deixa as respostas mais rápidas e baratas. Para consultas diretas a uma tabela, o esforço `medium` padrão não acrescenta nada.
- **`task_type` do Gemini:** o SDK 2.1.9 já usa `RETRIEVAL_DOCUMENT` na ingestão e `RETRIEVAL_QUERY` na pergunta. Nada a configurar.

## Alternativas consideradas

- **`gemini-embedding-2`.** Não aceita o campo `task_type`, que o SDK 2.1.9 sempre envia. Exigiria atualizar o SDK.
- **`gpt-5-nano` ou `gpt-4o-mini`.** Mais conhecidos, mas com desligamento marcado ou já descontinuados.
- **`gemini-3.1-flash-lite`.** Era o plano B caso o `gemini-3.5-flash-lite` não funcionasse pelo SDK fixado. Não foi preciso.
- **Enviar `temperature=0` sempre.** Quebra com o `gpt-6-luna`.

## Consequências

- As respostas do `gpt-6-luna` não são determinísticas, porque ele só aceita a `temperature` padrão. Nos testes, o conteúdo se manteve, mas a forma varia ("R$ 10.000.000,00" ou "O faturamento foi de R$ 10.000.000,00"). Por isso, o validador confere o valor, não a frase inteira, nas perguntas sobre o PDF.
- Numa das execuções, o `gpt-6-luna` respondeu em inglês ("Grão Transporte S.A. was founded in 1931."). O prompt do enunciado não define o idioma e não pode ser alterado.
- A regra que identifica os modelos de raciocínio da OpenAI é por prefixo (`o\d`, `gpt-5`, `gpt-6`). Um modelo da família que não seja de raciocínio, como o `gpt-5-chat-latest`, seria tratado como de raciocínio (sem `temperature` e com `reasoning_effort`). Só afeta quem trocar o modelo no `.env` para um desses, e a família gpt-5 tem desligamento marcado para 11/12/2026.
- O `ChatGoogleGenerativeAI` 2.1.9 envia uma `temperature` padrão (0.7) mesmo quando o código não a define. Hoje o `gemini-3.5-flash-lite` a ignora. Se um modelo futuro passar a recusá-la, será preciso atualizar o SDK.
- Os nomes de modelos mudam com frequência. A tabela acima vale para a data da consulta.
