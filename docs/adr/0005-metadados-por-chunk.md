# ADR 0005: metadados enriquecidos por chunk

- **Status:** Aceito (2026-11-30)

## Contexto

O `PyPDFLoader` gera, para cada página, metadados como `producer`, `creator`, `title`, `source` (o caminho do arquivo), `total_pages`, `page` e `page_label`, e alguns vêm vazios (`creationdate`). Para depurar a busca e conferir de onde veio cada vetor, é útil saber a página, a posição do chunk e com qual modelo e versão do PDF ele foi gerado.

## Decisão

Cada chunk é gravado como um novo `Document`, com:

- os metadados do loader, **sem os valores vazios**;
- `source`: só o nome do arquivo (`document.pdf`), não o caminho absoluto da máquina de quem ingeriu;
- `page` e `page_label`: vindos do loader;
- `chunk_index`: posição do chunk na ingestão, a partir de 0;
- `embedding_provider` e `embedding_model`;
- `ingested_at`: data e hora UTC em ISO 8601, a mesma para todos os chunks da ingestão;
- `pdf_sha256`: o hash do PDF ingerido.

## Alternativas consideradas

- **Gravar os metadados do loader sem tratamento.** Gravaria campos vazios e o caminho absoluto do arquivo.
- **Não gravar metadados extras.** O modo debug do chat perderia a página de cada trecho, e uma consulta direta no banco não mostraria qual ingestão gerou cada vetor.

## Consequências

- O modo debug (`--debug`) mostra a página de cada trecho recuperado.
- Os metadados **não** entram no CONTEXTO enviado ao LLM, que leva só o texto (ADR 0007).
- O `cmetadata` de cada chunk é `jsonb` (`use_jsonb=True`) e pode ser consultado no banco, por exemplo `SELECT cmetadata->>'page' FROM langchain_pg_embedding`.
