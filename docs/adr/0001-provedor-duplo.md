# ADR 0001: provedor duplo (OpenAI e Gemini) via `LLM_PROVIDER`

- **Status:** Aceito (2026-11-30)

## Contexto

O enunciado aceita OpenAI ou Gemini, e o `.env.example` original já trazia variáveis dos dois. Quem corrige o desafio pode ter a chave de só um deles. O projeto precisa rodar com qualquer uma sem edição de código.

## Decisão

- A variável `LLM_PROVIDER` escolhe o provedor: `openai`, `gemini` ou `auto` (padrão).
- Com `auto`, o projeto usa a OpenAI se `OPENAI_API_KEY` estiver preenchida e, se não, o Gemini. Com as duas chaves, vence a OpenAI.
- Embeddings e LLM vêm sempre do **mesmo** provedor. Não há combinação, por exemplo, de embeddings da OpenAI com o chat do Gemini.
- Os modelos de cada provedor têm padrão no código e podem ser trocados no `.env` (`OPENAI_EMBEDDING_MODEL`, `OPENAI_CHAT_MODEL`, `GOOGLE_EMBEDDING_MODEL`, `GOOGLE_CHAT_MODEL`). Ver o ADR 0008.

## Alternativas consideradas

- **Só um provedor.** É mais simples, mas obriga quem corrige a ter aquela chave específica.
- **Escolher embeddings e LLM separadamente.** Dobra as combinações a testar e não traz ganho para este desafio.
- **`LLM_PROVIDER` obrigatório.** Exigiria mais um passo de configuração. Com `auto`, basta preencher uma chave.

## Consequências

- Com uma chave qualquer no `.env`, `python src/ingest.py` e `python src/chat.py` funcionam sem outros ajustes.
- Cada provedor gera vetores com dimensão diferente (1536 e 3072). O ADR 0004 trata disso com uma collection por modelo.
- Trocar de provedor exige rodar a ingestão para ele uma vez. Sem isso, o chat avisa que a base está vazia para aquele modelo.
- O validador `scripts/validar_rag.py --provider openai|gemini` testa cada provedor sem editar o `.env`.
