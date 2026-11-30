# Registros de decisão de arquitetura (ADRs)

Cada arquivo registra uma decisão tomada na implementação: o problema, o que foi escolhido, o que ficou de fora e o que muda por causa disso.

| ADR | Decisão | Status |
|---|---|---|
| [0001](0001-provedor-duplo.md) | Provedor duplo (OpenAI e Gemini) via `LLM_PROVIDER` | Aceito |
| [0002](0002-versoes-e-python-311.md) | Manter as versões fixadas do repositório base e usar Python 3.11 | Aceito |
| [0003](0003-modulo-config.md) | Módulo compartilhado `src/config.py` | Aceito |
| [0004](0004-collection-por-modelo.md) | Uma collection por modelo de embedding, recriação e skip por fingerprint | Aceito |
| [0005](0005-metadados-por-chunk.md) | Metadados enriquecidos por chunk | Aceito |
| [0006](0006-search-prompt-chain-lcel.md) | `search_prompt` devolve uma chain LCEL | Aceito |
| [0007](0007-recuperacao.md) | Recuperação com k=10, CONTEXTO só com texto e cabeçalho sem tratamento | Aceito |
| [0008](0008-modelos-e-parametros.md) | Modelos e parâmetros do LLM | Aceito |
| [0009](0009-cli.md) | CLI: loop, sem memória, modo debug e validação do `.env` | Aceito |
| [0010](0010-lotes-e-retry.md) | Resiliência da ingestão: lotes e retry | Aceito |
| [0011](0011-estrategia-de-testes.md) | Estratégia de testes | Aceito |
| [0012](0012-bootstrap-vector-ext.md) | Correção do `bootstrap_vector_ext` no `docker-compose.yml` | Aceito |

## Template

```markdown
# ADR NNNN: título curto

- **Status:** Proposto | Aceito | Substituído por ADR NNNN (AAAA-MM-DD)

## Contexto

O problema e as restrições que levaram à decisão.

## Decisão

O que foi escolhido, de forma que dê para conferir no código.

## Alternativas consideradas

O que ficou de fora e por quê.

## Consequências

O que fica melhor, o que fica pior e o que passa a exigir cuidado.
```
