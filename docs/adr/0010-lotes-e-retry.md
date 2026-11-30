# ADR 0010: resiliência da ingestão: lotes e retry

- **Status:** Aceito (2026-11-30)

## Contexto

- A ingestão gera embeddings para 67 chunks numa sequência de chamadas à API. Um erro transitório (rate limit, timeout, 5xx) no meio faria perder tudo.
- O free tier do Gemini limita os embeddings a **30.000 tokens por minuto** por modelo. O PDF inteiro passa disso. Na prática, o 4º lote recebe HTTP 429 com "Please retry in ~44s".
- O `GoogleGenerativeAIEmbeddings` 2.1.9 abre no construtor um canal gRPC assíncrono que o código síncrono nunca usa. Quando esse canal é destruído no encerramento do Python, o `grpcio` imprime `AttributeError: 'NoneType' object has no attribute 'POLLER'`. O código de saída continua 0, mas a mensagem aparece ao sair do chat e da validação.

## Decisão

- **Lotes de 20 chunks** com `add_documents`, com o progresso impresso ("lote 3/4 gravado").
- **Retry com `tenacity`** em cada lote, até **5 tentativas**, **só para erros transitórios**: `RateLimitError`, `ResourceExhausted`, `ServiceUnavailable`, `DeadlineExceeded`, timeouts, falhas de conexão e códigos HTTP 408, 429 e 5xx, procurados também na cadeia de causas da exceção. Chave inválida ou modelo inexistente falham na hora.
- **Espera:** se a mensagem de erro traz a dica do servidor ("retry in Ns"), a espera é essa dica + 1 s, com teto de 90 s. Sem dica, backoff exponencial de 2 a 30 s.
- **Mensagens curtas:** o aviso de retry e o erro final mostram só o tipo e a primeira linha da exceção (`short_error`). As do Google trazem o objeto de quota inteiro.
- **Nenhuma chamada à API fora do retry:** a dimensão dos vetores, gravada no `cmetadata`, vem do banco (`vector_dims`), e não de uma chamada extra a `embed_query`, que poderia receber um 429 depois de todos os lotes gravados.
- **Embeddings do Gemini com `transport="rest"`.** Com REST, nenhum canal gRPC é criado e o traceback some. O 429 continua chegando com `code=429` e com a dica "retry in Ns" na cadeia de causas, então o retry funciona igual.
- Se todas as tentativas falharem, a collection fica `incomplete` (ADR 0004) e a próxima execução refaz a ingestão.

## Alternativas consideradas

- **Um único `add_documents` com todos os chunks.** Um 429 perderia a ingestão inteira.
- **Backoff exponencial puro (2, 4, 8, 16 s).** Era a primeira versão. Desistia antes de a cota do Gemini voltar, que pede uns 45 s.
- **Retry para qualquer exceção.** Repetiria 5 vezes um erro de chave inválida.
- **Fechar o canal gRPC na saída do programa.** Depende de detalhes internos do SDK. Com REST, o problema não existe.

## Consequências

- Com a OpenAI, a ingestão leva cerca de 12 s. Com o free tier do Gemini, de 70 a 120 s, conforme as esperas pela cota (uma ou duas, de até 60 s), e termina sozinha.
- O transporte REST vale só para os embeddings do Gemini. O chat do Gemini continua com o gRPC síncrono padrão, que não tem esse problema.
- `is_transient`, `retry_after`, `wait_seconds` e o fluxo de lotes com fakes estão cobertos em `tests/test_ingest.py`, e o transporte REST em `tests/test_config.py`.
