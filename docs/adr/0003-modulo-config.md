# ADR 0003: módulo compartilhado `src/config.py`

- **Status:** Aceito (2026-11-30)

## Contexto

`ingest.py`, `search.py` e `chat.py` precisam das mesmas coisas: ler o `.env`, escolher o provedor, montar embeddings e LLM e abrir o PGVector na collection certa. Repetir isso nos três arquivos espalharia as regras do ADR 0001 e do ADR 0004 e abriria espaço para divergência entre a ingestão e a busca.

## Decisão

Criar `src/config.py`, importado pelos três scripts, com:

- `load_settings(env=None, require_pdf=False)`: carrega o `.env` da raiz do repositório (independente da pasta de onde o script é chamado), aplica os padrões e devolve um `Settings` imutável. A chave fica com `repr=False` e não aparece em logs nem em tracebacks.
- `ConfigError`: reúne **todos** os problemas encontrados (chave ausente, `LLM_PROVIDER` inválido, `LLM_TEMPERATURE` não numérica, `OPENAI_REASONING_EFFORT` inválido, PDF inexistente na ingestão) numa única mensagem.
- `get_embeddings()` e `get_chat_model()`: as factories dos dois provedores. `chat_model_kwargs()` e `accepts_temperature()` decidem quais parâmetros vão para cada modelo (ADR 0008).
- `collection_name()` e `get_vector_store()`: o nome da collection por modelo e o `PGVector` com `use_jsonb=True`.
- `read_collection_metadata()`, `write_collection_metadata()` e `collection_stats()`: leem e gravam o `cmetadata` da collection em `langchain_pg_collection` e contam os vetores gravados e sua dimensão (ADR 0004).
- `short_error()` e `saida_tolerante()`: a mensagem de erro resumida e a saída tolerante a encoding, usadas pelos três scripts e pelo validador (ADR 0009).

Os três arquivos obrigatórios mantêm seus papéis: `ingest.py` ingere, `search.py` monta a chain e `chat.py` conversa.

## Alternativas consideradas

- **Código duplicado em cada script.** É o que o esqueleto do enunciado sugere, mas as regras de provedor e collection ficariam em três lugares.
- **Transformar `src/` em pacote.** Quebraria a forma de execução do enunciado (`python src/ingest.py`). Como o Python põe `src/` no `sys.path` ao rodar um script dali, `from config import ...` funciona sem pacote.
- **Usar `pydantic-settings`.** Já está nas dependências, mas uma dataclass com validação explícita é suficiente e mais fácil de testar.

## Consequências

- As regras ficam num lugar só e são testadas uma vez (`tests/test_config.py`).
- `read_collection_metadata()`, `write_collection_metadata()` e `collection_stats()` usam SQL direto nas tabelas internas `langchain_pg_collection` e `langchain_pg_embedding`. Isso é aceitável porque o `langchain-postgres` está fixado em 0.0.15 (ADR 0002), mas precisa ser revisto se a biblioteca for atualizada.
- Os testes chamam `load_settings(env={...})` com um dicionário, sem tocar no `.env` real.
