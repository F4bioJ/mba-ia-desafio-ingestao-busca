# ADR 0004: uma collection por modelo de embedding, recriação e skip por fingerprint

- **Status:** Aceito (2026-11-30)

## Contexto

- O enunciado avisa que, ao trocar o modelo de embedding, a ingestão passa a falhar por incompatibilidade de dimensão, e que cabe ao usuário apagar a collection ou o volume.
- Rodar `python src/ingest.py` duas vezes não deve duplicar os vetores nem gastar chamadas de API à toa.
- Uma ingestão interrompida no meio (rede, rate limit) não pode deixar o chat respondendo com uma base pela metade.

## Decisão

- **Uma collection por modelo de embedding.** O nome é `{PG_VECTOR_COLLECTION_NAME}_{slug do modelo}`: o modelo em minúsculas, sem o prefixo `models/` e com `[^a-z0-9]+` trocado por `_`. Exemplos: `documentos_text_embedding_3_small` e `documentos_gemini_embedding_001`.
- **Fingerprint da ingestão:** `sha256` de um JSON canônico com o `sha256` do PDF, o provedor, o modelo de embedding, `chunk_size` 1000, `chunk_overlap` 150 e a versão do splitter. Fica gravado no `cmetadata` da collection.
- **Skip:** antes de abrir o store, a ingestão lê o `cmetadata`. Se o fingerprint for igual e o `status` for `complete`, imprime "Nada a fazer" e sai com código 0. `--force` refaz mesmo assim.
- **Recriação:** quando precisa refazer, a ingestão apaga e recria **só a collection do modelo atual** (`pre_delete_collection=True`). As collections de outros modelos ficam intocadas. Na primeira ingestão, a collection ainda não existe e o `pre_delete` fica desligado, o que evita o aviso "Collection not found" do `langchain-postgres`.
- **Status:** a collection nasce com `status: incomplete`. Só depois do último lote a ingestão grava `status: complete`, junto com `chunk_count`, `embedding_dim`, `pages` e `ingested_at`. O chat recusa uma collection ausente ou `incomplete` e manda rodar a ingestão.
- **IDs determinísticos:** `{8 primeiros caracteres do fingerprint}-{índice com 4 dígitos}`.

## Alternativas consideradas

- **Uma collection única, apagada ao trocar de modelo.** É o caminho do enunciado, mas obriga a reingerir toda vez que se alterna entre provedores.
- **Versionar as ingestões (histórico, rollback).** Não faz sentido para um PDF fixo.
- **Comparar só o hash do PDF.** Não perceberia mudanças de modelo ou de chunking.

## Consequências

- Na versão 0.0.15 do `langchain-postgres`, sem `embedding_length`, a coluna `embedding` é `vector` **sem dimensão fixa**, e as buscas filtram por collection antes de calcular a distância. Por isso as collections de 1536 dimensões (OpenAI) e 3072 (Gemini) coexistem na mesma tabela sem erro. Isso foi verificado com os dois provedores ingeridos ao mesmo tempo.
- Sem dimensão fixa não há índice HNSW (que também é limitado a 2000 dimensões). Com 67 chunks por collection, a busca sequencial é instantânea.
- A segunda execução de `python src/ingest.py` termina em segundos, sem chamar a API.
- A decisão de pular depende do `cmetadata`, gravado por SQL direto (ADR 0003).
