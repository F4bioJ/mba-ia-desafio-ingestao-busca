# ADR 0006: `search_prompt` devolve uma chain LCEL

- **Status:** Aceito (2026-11-30)

## Contexto

O esqueleto do repositório base define `search_prompt(question=None)` em `search.py`, e o `chat.py` faz `chain = search_prompt()` e trata o retorno vazio como falha de inicialização (`if not chain`). O contrato precisa respeitar esse esqueleto e ser testável sem rede nem banco.

## Decisão

- `build_chain(store, llm, k=10, on_results=None)` monta a chain:

  ```text
  {"contexto": RunnableLambda(retrieve), "pergunta": RunnablePassthrough()}
      | PromptTemplate.from_template(PROMPT_TEMPLATE)
      | llm
      | StrOutputParser()
  ```

  `retrieve` chama `store.similarity_search_with_score(pergunta, k=10)`, repassa os pares `(Document, score)` ao gancho `on_results` (usado pelo modo debug) e devolve os textos concatenados.
- `search_prompt(question=None, debug=None)`:
  - sem `question`, devolve a chain, e o `chat.py` chama `chain.invoke(pergunta)`;
  - com `question`, devolve a resposta pronta (`str`);
  - em qualquer erro de inicialização (`.env` inválido, banco fora do ar, collection vazia ou `incomplete`, falha ao criar o cliente do provedor), imprime o motivo em `stderr` e devolve `None`.
- O `PROMPT_TEMPLATE` é o do enunciado, **sem nenhum caractere alterado**. Um teste confere isso.

## Alternativas consideradas

- **Uma função que faz busca e chamada ao LLM em sequência, sem LCEL.** Funciona, mas foge do estilo do curso e da composição que o LangChain oferece.
- **`create_retrieval_chain` ou um retriever padrão.** O `as_retriever()` descarta o score, que o modo debug mostra, e o enunciado pede `similarity_search_with_score` explicitamente.
- **Levantar exceção em vez de devolver `None`.** Contrariaria o `if not chain` do esqueleto.

## Consequências

- `build_chain` é pura e é testada com um store falso e um LLM falso (`tests/test_search.py`), conferindo `k == 10`, o separador entre trechos e o template intacto.
- O mesmo `search_prompt()` serve ao chat, ao validador ponta a ponta e a um uso direto: `python -c "from search import search_prompt; print(search_prompt('...'))"`, com `src/` no `PYTHONPATH`.
- A chain é sem estado. Cada `invoke` é uma pergunta independente (ADR 0009).
