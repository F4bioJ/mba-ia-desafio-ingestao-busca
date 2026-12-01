# Testes

Catálogo do que a suíte `pytest` verifica, arquivo por arquivo. A estratégia (por que não há chamada de API, por que existem testes contra o banco real) está no [ADR 0011](../docs/adr/0011-estrategia-de-testes.md). Como rodar está no [README principal](../README.md#testes).

São **185 testes** em 7 arquivos. Nenhum chama a API da OpenAI ou do Google: store, LLM, chain e entradas do terminal são trocados por fakes. Só os 5 testes marcados com `integration` usam o Postgres do `docker compose`, com embeddings falsos (`DeterministicFakeEmbedding`), e são pulados quando o banco não responde.

Para ver a lista completa com os nomes de cada teste:

```bash
pytest --collect-only -q
```

Os nomes descrevem o comportamento esperado, por exemplo `test_linha_vazia_e_ignorada` ou `test_chain_busca_com_k_10`.

## Requisitos do enunciado e onde são testados

| Requisito | Onde | Como |
|---|---|---|
| Chunks de 1000 caracteres com overlap de 150 | `test_ingest.py`, grupo "Splitter" | parâmetros do splitter, tamanho máximo e sobreposição entre chunks consecutivos |
| Cada chunk vira embedding e vai para o pgVector | `test_ingest.py`, grupo "Fluxo completo"; `test_ingest_db.py` | ingestão do `document.pdf` real com store falso, e depois com o Postgres real |
| Vetorizar a pergunta e buscar com `k=10` | `test_search.py`, grupo "Chain" | o store falso registra `similarity_search_with_score(pergunta, 10)` |
| Usar o prompt do enunciado | `test_search.py`, grupo "Prompt" | sha256 do `PROMPT_TEMPLATE` igual ao do repositório base |
| CONTEXTO com os resultados concatenados | `test_search.py`, grupo "Chain" | o prompt que chega ao LLM é comparado por inteiro |
| Pergunta fora do contexto recebe a frase padrão | `test_search.py` e `test_validar_rag.py` | a chain entrega a frase sem aspas; com o modelo real, `scripts/validar_rag.py` |
| Chat no terminal com `PERGUNTA:` / `RESPOSTA:` | `test_chat.py`, grupo "Loop do chat" | entradas e saída falsas, sem terminal |
| OpenAI ou Gemini | `test_config.py`, grupos "Provedor" e "Factories" | escolha do provedor pelo `.env` e montagem dos objetos de cada SDK |

O `docker-compose.yml` não é coberto pelo `pytest`. A correção do `bootstrap_vector_ext` está no [ADR 0012](../docs/adr/0012-bootstrap-vector-ext.md).

## `test_config.py` (51 testes)

Módulo [`src/config.py`](../src/config.py): leitura e validação do `.env`, escolha do provedor e montagem de embeddings, LLM e PGVector. Sem rede e sem banco.

| Grupo | Testes | O que verifica | Decisão |
|---|---|---|---|
| Provedor (`LLM_PROVIDER`) | 9 | `auto` escolhe pela chave preenchida e prefere a OpenAI quando há as duas; vazio vale `auto`; `gemini` explícito ignora a chave da OpenAI; aceita maiúsculas e espaços; sem a chave certa, a mensagem cita a variável; valor inválido é erro | [0001](../docs/adr/0001-provedor-duplo.md) |
| Erros de configuração | 2 | `ConfigError` lista todos os problemas de uma vez; PDF ausente só é erro quando a ingestão exige | [0003](../docs/adr/0003-modulo-config.md), [0009](../docs/adr/0009-cli.md) |
| Padrões e variáveis | 18 | modelos padrão de cada provedor, `DATABASE_URL`, nome base da collection; variável vazia usa o padrão; modelos trocáveis pelo `.env`; `PDF_PATH` padrão, relativo e absoluto; `DEBUG` com 6 valores verdadeiros e 4 falsos; a chave não aparece no `repr` | [0003](../docs/adr/0003-modulo-config.md), [0008](../docs/adr/0008-modelos-e-parametros.md) |
| Nome da collection | 3 | uma collection por modelo (`documentos_text_embedding_3_small`), sem o prefixo `models/` do Gemini, com o nome base do `.env` | [0004](../docs/adr/0004-collection-por-modelo.md) |
| Parâmetros do LLM | 13 | só vai ao modelo o que o `.env` define; o nome do modelo não muda os parâmetros (5 modelos); `LLM_TEMPERATURE` vai para o Gemini; `OPENAI_REASONING_EFFORT` não vai para o Gemini; o `.env.example` gera parâmetros aceitos pelos modelos padrão (o `gpt-6-luna` recusa `temperature=0`) | [0008](../docs/adr/0008-modelos-e-parametros.md) |
| Factories | 3 | `get_embeddings` e `get_chat_model` devolvem as classes certas de cada SDK; o Gemini usa transporte REST, sem o canal gRPC que imprime traceback ao encerrar | [0003](../docs/adr/0003-modulo-config.md) |
| Leitura do `.env` | 1 | sem `env` explícito, lê o `.env` e as variáveis do ambiente | [0003](../docs/adr/0003-modulo-config.md) |
| Saída no terminal | 2 | `short_error` mostra só a primeira linha do erro; `saida_tolerante` reconfigura stdout e stderr com `errors="replace"` | [0009](../docs/adr/0009-cli.md) |

## `test_config_db.py` (4 testes, `integration`)

Funções do `config.py` que falam com o banco, contra o Postgres real e uma collection temporária `pytest_<sufixo>`, apagada no fim de cada teste.

| Teste | O que verifica |
|---|---|
| `test_collection_inexistente_devolve_none` | ler o `cmetadata` de uma collection que não existe devolve `None` |
| `test_grava_e_le_o_cmetadata_da_collection` | o status da ingestão é gravado e lido no `cmetadata` da collection |
| `test_nome_da_collection_no_banco` | a collection aparece em `langchain_pg_collection` com o nome calculado |
| `test_collection_stats_conta_vetores_e_dimensao` | `collection_stats` devolve quantidade de vetores e dimensão: inexistente, vazia e com 3 vetores |

## `test_ingest.py` (57 testes)

Módulo [`src/ingest.py`](../src/ingest.py). O PGVector e a API são trocados por fakes; o fluxo completo lê o `document.pdf` real.

| Grupo | Testes | O que verifica | Decisão |
|---|---|---|---|
| Splitter | 4 | `chunk_size=1000` e `chunk_overlap=150`; nenhum chunk passa de 1000 caracteres; chunks consecutivos se sobrepõem; linhas curtas não são cortadas no meio | enunciado |
| Metadados | 3 | cada chunk recebe `source`, `page`, `chunk_index`, provedor, modelo, data e sha256 do PDF; metadados vazios são removidos; os documentos originais não são alterados | [0005](../docs/adr/0005-metadados-por-chunk.md) |
| Fingerprint | 8 | sha256 do arquivo; fingerprint estável para a mesma entrada e diferente se mudar PDF, provedor, modelo, `chunk_size`, `chunk_overlap` ou collection | [0004](../docs/adr/0004-collection-por-modelo.md) |
| Decisão de pular | 6 | só pula com status `complete` e o mesmo fingerprint; refaz se não há collection, se está `incomplete`, se o fingerprint mudou ou com `--force` | [0004](../docs/adr/0004-collection-por-modelo.md) |
| Lotes e IDs | 6 | lotes de 20; IDs determinísticos por chunk; os lotes vão com os IDs certos e avisam o progresso; erro transitório é repetido, erro permanente não; desiste depois de 5 tentativas | [0010](../docs/adr/0010-lotes-e-retry.md) |
| Erros transitórios | 20 | HTTP 408, 429 e 5xx são transitórios, 400 a 404 não; timeout e conexão são transitórios; erro do Google embrulhado é reconhecido pela causa; a espera usa o "retry in Ns" do servidor com folga, tem teto de 90 s e cresce em 2, 4, 8, 16, 30 s sem dica | [0010](../docs/adr/0010-lotes-e-retry.md) |
| Fluxo completo | 10 | pula sem criar o store; ingestão completa grava status `incomplete`, depois `complete` com contagem e dimensão lidas do banco; collection existente é recriada; não marca `complete` se a contagem no banco não bate ou se o `UPDATE` não altera nada; `.env` inválido, banco fora do ar, falha na API e PDF ilegível saem com código 1 e mensagem curta, sem traceback | [0004](../docs/adr/0004-collection-por-modelo.md), [0010](../docs/adr/0010-lotes-e-retry.md) |

## `test_ingest_db.py` (1 teste, `integration`)

| Teste | O que verifica |
|---|---|
| `test_mesma_ingestao_em_duas_collections_nao_se_sobrescreve` | ingerir o mesmo PDF com o mesmo modelo em duas collections deixa as duas completas. A chave primária de `langchain_pg_embedding` é global, e os fakes não pegavam a colisão de IDs ([ADR 0004](../docs/adr/0004-collection-por-modelo.md)) |

## `test_search.py` (31 testes)

Módulo [`src/search.py`](../src/search.py). O store devolve 12 trechos falsos com score, e o LLM falso guarda o prompt recebido.

| Grupo | Testes | O que verifica | Decisão |
|---|---|---|---|
| Prompt | 2 | o `PROMPT_TEMPLATE` é idêntico ao do repositório base (sha256) e tem `{contexto}`, `{pergunta}` e a frase padrão | enunciado |
| Chain | 14 | busca com `k=10`; o prompt final tem os trechos separados por linha em branco e a pergunta; o CONTEXTO leva só o texto, sem metadados nem score; devolve o texto do LLM; a frase padrão sai sem aspas (4 variações de aspas) e outras respostas com aspas ficam intactas (3 casos); o gancho do debug recebe os pares com score | [0006](../docs/adr/0006-search-prompt-chain-lcel.md), [0007](../docs/adr/0007-recuperacao.md) |
| Saída do debug | 4 | `format_results` mostra posição, score, página e o início do trecho; usa `page_label` quando existe; tolera trecho sem página; numera de 1 a 10 | [0009](../docs/adr/0009-cli.md) |
| `search_prompt` | 11 | com pergunta devolve a resposta, sem pergunta devolve a chain; collection inexistente ou incompleta, `.env` inválido, banco fora do ar e erro ao montar o LLM devolvem `None` com uma mensagem que diz o que fazer; o debug imprime os trechos só quando ligado | [0006](../docs/adr/0006-search-prompt-chain-lcel.md), [0009](../docs/adr/0009-cli.md) |

## `test_chat.py` (25 testes)

Módulo [`src/chat.py`](../src/chat.py). A chain, a leitura do teclado e a impressão são falsas.

| Grupo | Testes | O que verifica | Decisão |
|---|---|---|---|
| Loop do chat | 16 | formato `PERGUNTA:` / `RESPOSTA:` do enunciado; a pergunta chega sem espaços nas pontas; mostra como sair; ignora linha vazia; `sair`, `exit` e `quit` encerram, em qualquer caixa (6 casos); EOF e Ctrl+C encerram sem traceback, na leitura ou durante a resposta; erro da chain aparece em uma linha e não derruba o loop; sem memória, cada pergunta vai sozinha | [0009](../docs/adr/0009-cli.md) |
| `main` | 6 | sem chain, avisa e sai com código 1; com chain, abre o chat; `--debug` liga o debug da chain e do cabeçalho por parâmetro, sem alterar o ambiente, e sem a flag vale o `DEBUG` do `.env`; saída redirecionada em cp1252 não quebra com caracteres fora do encoding | [0009](../docs/adr/0009-cli.md) |
| Cabeçalho | 3 | mostra provedor, modelos e collection, sem a chave; indica o modo debug, venha ele do `.env` ou do `--debug` | [0009](../docs/adr/0009-cli.md) |

## `test_validar_rag.py` (16 testes)

Script [`scripts/validar_rag.py`](../scripts/validar_rag.py), que faz a validação ponta a ponta com o banco e o modelo reais. Aqui são testados os critérios e o laço do script, com uma chain falsa.

| Grupo | Testes | O que verifica |
|---|---|---|
| Casos | 2 | as 7 perguntas na ordem do plano; a frase padrão é a mesma do `PROMPT_TEMPLATE` |
| Critérios | 10 | fora do contexto só aceita a frase exata, sem aspas (3 perguntas); SuperTechIABrazil aceita "10.000.000" ou "10 milhões" e recusa outros valores (4 casos); as outras perguntas do PDF exigem o valor exato (3 casos) |
| Execução | 4 | conta os aprovados e mostra a resposta recebida quando falha; erro da chain conta como falha e o laço segue; sem chain, sai com código 1; `--debug` vai para a chain por parâmetro |

As 7 perguntas e os critérios da validação ponta a ponta estão no [ADR 0011](../docs/adr/0011-estrategia-de-testes.md).
