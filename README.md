# Ingestão e Busca Semântica com LangChain e Postgres

RAG mínimo em Python: ingere o `document.pdf` num PostgreSQL com pgVector e responde perguntas pelo terminal usando apenas o conteúdo do PDF. Funciona com **OpenAI** ou **Gemini**.

Enunciado original do desafio: [devfullcycle/mba-ia-desafio-ingestao-busca](https://github.com/devfullcycle/mba-ia-desafio-ingestao-busca#readme).

```text
PERGUNTA: Qual o faturamento da Empresa SuperTechIABrazil?
RESPOSTA: R$ 10.000.000,00

PERGUNTA: Quantos clientes temos em 2024?
RESPOSTA: Não tenho informações necessárias para responder sua pergunta.
```

## Sumário

- [Como funciona](#como-funciona)
- [Pré-requisitos](#pré-requisitos)
- [Configuração](#configuração)
- [Execução](#execução)
- [Trocar de provedor ou de modelo](#trocar-de-provedor-ou-de-modelo)
- [Testes](#testes)
- [Solução de problemas](#solução-de-problemas)
- [Limitações](#limitações)
- [Decisões de arquitetura](#decisões-de-arquitetura)

## Como funciona

```mermaid
flowchart LR
    pdf[("document.pdf")] --> ingest["src/ingest.py<br/>chunks 1000/150 + embeddings"]
    ingest --> db[("PostgreSQL + pgVector<br/>uma collection por modelo")]
    user(["Pergunta no terminal"]) --> chat["src/chat.py"]
    chat --> search["src/search.py<br/>busca k=10 + prompt + LLM"]
    search <--> db
    search --> resp(["Resposta"])
```

| Arquivo | Papel |
|---|---|
| `src/ingest.py` | Lê o PDF, divide em chunks de 1000 caracteres com overlap de 150, gera os embeddings e grava no pgVector. Pula a ingestão se nada mudou. |
| `src/search.py` | `search_prompt()` monta a chain: vetoriza a pergunta, busca os 10 trechos mais próximos (`similarity_search_with_score(query, k=10)`), preenche o prompt do enunciado e chama o LLM. |
| `src/chat.py` | Chat no terminal (`PERGUNTA:` / `RESPOSTA:`) até `sair`. |
| `src/config.py` | Configuração compartilhada: lê e valida o `.env`, escolhe o provedor e monta embeddings, LLM e PGVector. |
| `scripts/validar_rag.py` | Validação ponta a ponta com 7 perguntas conhecidas. |
| `tests/` | Testes `pytest`, sem rede ([catálogo](tests/README.md)). |
| `docs/adr/` | Registros das decisões de arquitetura. |

## Pré-requisitos

- **Docker** com **Docker Compose**.
- **Python 3.11.** As versões fixadas no `requirements.txt` foram testadas com ele. Versões mais novas podem não ter pacotes prontos para todas as dependências.
- Uma chave de API da **OpenAI** ou do **Google (Gemini)**.

## Configuração

Copie o modelo do `.env` e preencha **uma** das chaves:

```bash
cp .env.example .env            # bash (Linux, macOS, Git Bash)
```

```powershell
Copy-Item .env.example .env     # PowerShell (Windows)
```

```dotenv
OPENAI_API_KEY=sk-...           # ou
GOOGLE_API_KEY=AIza...
```

O resto já vem preenchido com os padrões. Todas as variáveis:

| Variável | Padrão | Descrição |
|---|---|---|
| `LLM_PROVIDER` | `auto` | `openai`, `gemini` ou `auto` (OpenAI se `OPENAI_API_KEY` estiver preenchida e, se não, Gemini). |
| `OPENAI_API_KEY` | | Chave da OpenAI. |
| `OPENAI_EMBEDDING_MODEL` | `text-embedding-3-small` | Modelo de embedding da OpenAI. |
| `OPENAI_CHAT_MODEL` | `gpt-6-luna` | Modelo de chat da OpenAI. |
| `OPENAI_REASONING_EFFORT` | vazio: não envia (o `.env.example` traz `low`) | Esforço de raciocínio (`none` a `max`). Só para modelos de raciocínio, como o `gpt-6-luna`. |
| `GOOGLE_API_KEY` | | Chave do Google AI Studio. |
| `GOOGLE_EMBEDDING_MODEL` | `models/gemini-embedding-001` | Modelo de embedding do Gemini. |
| `GOOGLE_CHAT_MODEL` | `gemini-3.5-flash-lite` | Modelo de chat do Gemini. |
| `LLM_TEMPERATURE` | vazio: não envia | Temperature do LLM, nos dois provedores. Deixe vazia com os modelos padrão. |
| `DATABASE_URL` | `postgresql+psycopg://postgres:postgres@localhost:5432/rag` | Banco do `docker-compose.yml`. |
| `PG_VECTOR_COLLECTION_NAME` | `documentos` | Nome base da collection. O nome final inclui o modelo: `documentos_text_embedding_3_small`. |
| `PDF_PATH` | `document.pdf` | Caminho do PDF, relativo à raiz do repositório. |
| `DEBUG` | `false` | `true` mostra no chat os trechos recuperados (o mesmo que `--debug`). |

Modelos padrão de cada provedor (consultados na documentação oficial em 2026-11-30):

| Provedor | Embeddings | Dimensão | Chat |
|---|---|---|---|
| OpenAI | `text-embedding-3-small` | 1536 | `gpt-6-luna` |
| Gemini | `models/gemini-embedding-001` | 3072 | `gemini-3.5-flash-lite` |

O motivo de cada escolha está no [ADR 0008](docs/adr/0008-modelos-e-parametros.md).

**Parâmetros do LLM.** Só vai para o modelo o que estiver preenchido no `.env`. O código não tenta deduzir pelo nome do modelo quais parâmetros ele aceita. O `.env.example` já traz a combinação certa para os modelos padrão: `LLM_TEMPERATURE` vazia (o `gpt-6-luna` recusa `0`) e `OPENAI_REASONING_EFFORT=low`. Ao trocar para um modelo da OpenAI sem raciocínio, como o `gpt-4o-mini`, esvazie o `OPENAI_REASONING_EFFORT` e, se quiser respostas mais estáveis, use `LLM_TEMPERATURE=0`.

## Execução

Todos os comandos rodam na raiz do repositório.

### 1. Subir o banco

```bash
docker compose up -d
docker compose ps -a
```

O `postgres_rag` deve aparecer como `healthy`, e o `bootstrap_vector_ext` como `Exited (0)`, depois de criar a extensão `vector`. Para conferir:

```bash
docker exec postgres_rag psql -U postgres -d rag -c "\dx"
```

### 2. Criar o ambiente virtual e instalar as dependências

bash (Linux, macOS):

```bash
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

PowerShell (Windows):

```powershell
py -3.11 -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

No Git Bash do Windows, a ativação é `source venv/Scripts/activate`.

### 3. Ingerir o PDF

```bash
python src/ingest.py
```

```text
Ingerindo document.pdf: 34 páginas, 67 chunks, openai / text-embedding-3-small -> collection documentos_text_embedding_3_small
  lote 1/4 gravado
  lote 2/4 gravado
  lote 3/4 gravado
  lote 4/4 gravado
Ingestão concluída
  arquivo:    document.pdf
  páginas:    34
  chunks:     67 (tamanho 1000, overlap 150)
  provedor:   openai / text-embedding-3-small
  dimensão:   1536
  collection: documentos_text_embedding_3_small
  tempo:      11.3 s
```

Rodar de novo sem mudar o PDF nem o modelo não refaz nada:

```text
Nada a fazer: PDF e configuração inalterados (collection documentos_text_embedding_3_small, 67 chunks). Use --force para refazer.
```

`python src/ingest.py --force` apaga e recria a collection do modelo atual mesmo assim. As collections de outros modelos não são tocadas.

O PDF gera 67 chunks, e não cerca de 50, porque o `RecursiveCharacterTextSplitter` divide cada página separadamente: as 34 páginas têm uns 1.300 caracteres cada e viram 2 chunks por página.

### 4. Conversar

```bash
python src/chat.py
```

```text
Chat RAG · provedor openai · chat gpt-6-luna · embeddings text-embedding-3-small
Collection documentos_text_embedding_3_small

Faça sua pergunta (digite 'sair' para encerrar):

PERGUNTA: Qual o faturamento da Empresa SuperTechIABrazil?
RESPOSTA: R$ 10.000.000,00

PERGUNTA: Quantos clientes temos em 2024?
RESPOSTA: Não tenho informações necessárias para responder sua pergunta.

PERGUNTA: sair
Até logo.
```

- `sair`, `exit`, `quit`, Ctrl+C ou Ctrl+D (Ctrl+Z e Enter no Windows) encerram.
- Cada pergunta é independente: o chat não tem memória da conversa.
- `python src/chat.py --debug` mostra, antes de cada resposta, os 10 trechos que foram para o prompt:

```text
PERGUNTA: Qual o faturamento da Alfa Energia S.A.?
[debug] 10 trechos recuperados (score = distância cosseno: menor é mais próximo)
  #1  score 0.2645  pág. 1  Nome da empresa Faturamento Ano de fundação | Alfa Agronegócio Indústria R$ 85.675.568,77 1931 | ...
  #2  score 0.4448  pág. 3  Azul Turismo LTDA R$ 3.816.747,30 2018 | Beta Ambiental Serviços R$ 4.691.323,98 1994 | ...
  ...
RESPOSTA: R$ 722.875.391,46
```

## Trocar de provedor ou de modelo

Cada modelo de embedding tem a **própria collection** (`documentos_text_embedding_3_small`, `documentos_gemini_embedding_001`). Para trocar:

1. Ajuste `LLM_PROVIDER` ou o modelo no `.env`. Se trocar o modelo de chat, ajuste também `LLM_TEMPERATURE` e `OPENAI_REASONING_EFFORT` ao que ele aceita (ver [Configuração](#configuração)).
2. Rode `python src/ingest.py` uma vez para o novo modelo.
3. Rode `python src/chat.py`.

As collections de modelos diferentes convivem no mesmo banco sem erro de dimensão, porque a coluna de vetores não tem dimensão fixa e cada busca filtra pela própria collection. Não é preciso apagar o volume ao trocar de modelo, ao contrário do que o enunciado alerta. Voltar ao modelo anterior não exige reingerir.

Se o chat for aberto antes da ingestão do novo modelo, ele avisa:

```text
Base vazia para o modelo gemini / models/gemini-embedding-001 (collection documentos_gemini_embedding_001). Rode `python src/ingest.py`.
```

Detalhes no [ADR 0004](docs/adr/0004-collection-por-modelo.md).

## Testes

```bash
pip install -r requirements-dev.txt
pytest
```

São 185 testes, sem chamadas de API, que rodam em cerca de 20 s. Os 5 testes de integração com o banco usam embeddings falsos e são pulados se o Postgres não estiver no ar.

| Arquivo | Testes | O que cobre |
|---|---|---|
| `test_config.py` | 51 | escolha do provedor, validação do `.env`, modelos padrão, nome da collection, parâmetros enviados ao LLM, montagem de embeddings e LLM |
| `test_config_db.py` | 4 | status da ingestão no `cmetadata` e contagem de vetores, no Postgres real |
| `test_ingest.py` | 57 | chunks de 1000/150, metadados, fingerprint e decisão de pular, lotes e retry, conferência no banco antes de marcar a ingestão como completa, erros sem traceback |
| `test_ingest_db.py` | 1 | duas collections com o mesmo PDF sem uma sobrescrever a outra, no Postgres real |
| `test_search.py` | 31 | `k=10`, prompt idêntico ao do enunciado, montagem do CONTEXTO, frase padrão sem aspas, modo debug, mensagens de erro |
| `test_chat.py` | 25 | formato `PERGUNTA:` / `RESPOSTA:`, linha vazia, `sair`, EOF, Ctrl+C, erro que não derruba o loop |
| `test_validar_rag.py` | 16 | critérios e laço da validação ponta a ponta |

O catálogo completo, com cada grupo de testes ligado ao requisito do enunciado e ao ADR correspondente, está em [`tests/README.md`](tests/README.md). Para listar os nomes de todos os testes: `pytest --collect-only -q`.

A validação ponta a ponta usa o banco e a API de verdade, e precisa da ingestão feita:

```bash
python scripts/validar_rag.py                    # provedor do .env
python scripts/validar_rag.py --provider gemini  # força um provedor
```

Ela faz 7 perguntas, 4 com valores do PDF e 3 fora do contexto, e sai com código 0 só se todas passarem:

```text
[1/7] PASSOU  Qual o faturamento da Empresa SuperTechIABrazil?  (2.0 s)
      critério: contém "10.000.000" ou "10 ... milhões"
      resposta: R$ 10.000.000,00
...
Resultado: 7/7 casos passaram.
```

Resultado em 2026-11-30: 7/7 com a OpenAI e 7/7 com o Gemini. Estratégia completa no [ADR 0011](docs/adr/0011-estrategia-de-testes.md).

## Solução de problemas

**`Configuração inválida no .env`.** A mensagem lista todas as variáveis com problema. O caso mais comum é nenhuma chave preenchida:

```text
Configuração inválida no .env:
  - Nenhuma chave de API: preencha OPENAI_API_KEY ou GOOGLE_API_KEY.
```

**`Não foi possível acessar o banco`.** O Postgres não está no ar ou a `DATABASE_URL` está errada. Rode `docker compose up -d` e confira com `docker compose ps -a`.

**Porta 5432 ocupada.** Outro Postgres está usando a porta. Descubra qual com `docker ps` (ou o serviço local do Postgres) e pare-o antes do `docker compose up -d`.

**`Conflict. The container name "/postgres_rag" is already in use`.** Existe um container com esse nome de outro projeto. Confira o que ele é com `docker ps -a` e, se puder, remova-o com `docker rm postgres_rag`. O volume dele não é apagado.

**Extensão `vector` ausente.** O serviço `bootstrap_vector_ext` cria a extensão quando o banco fica saudável (`docker compose logs bootstrap_vector_ext`). Mesmo sem ele, o `PGVector` cria a extensão na primeira ingestão. O compose do repositório base tinha um erro que impedia o bootstrap de rodar, corrigido aqui ([ADR 0012](docs/adr/0012-bootstrap-vector-ext.md)).

**Rate limit do Gemini (429) na ingestão.** O free tier limita os embeddings a 30.000 tokens por minuto, menos do que o PDF inteiro. A ingestão espera o tempo que o servidor pede e continua sozinha, levando de 70 a 120 s:

```text
  lote 3/4 gravado
  erro transitório (GoogleGenerativeAIError: Error embedding content: 429 POST ...); tentativa 3/5 em 60 s
  lote 4/4 gravado
```

Se as 5 tentativas falharem, a collection fica marcada como incompleta, e basta rodar `python src/ingest.py` de novo.

**`RESPOSTA: [erro ao consultar o modelo: BadRequestError: Error code: 400 ...]`.** O modelo recusou um parâmetro do `.env`, e a mensagem diz qual. Exemplo com `LLM_TEMPERATURE=0` no `gpt-6-luna`:

```text
RESPOSTA: [erro ao consultar o modelo: BadRequestError: Error code: 400 - {'error': {'message': "Unsupported value: 'temperature' does not support 0.0 with this model. ...
```

Esvazie a variável citada (`LLM_TEMPERATURE` ou `OPENAI_REASONING_EFFORT`) e abra o chat de novo.

**`models/embedding-001` devolve 404.** Esse modelo do `.env.example` original foi desligado pelo Google. Use `models/gemini-embedding-001`.

**`pip install` falha no Windows com `No such file or directory`** num arquivo do pacote `openai`. O caminho completo passou de 260 caracteres, o limite padrão do Windows. Clone o repositório numa pasta mais curta (por exemplo `C:\dev\`) ou habilite caminhos longos no Windows (`LongPathsEnabled`) e recrie o venv.

**PowerShell não deixa ativar o venv** (`execução de scripts foi desabilitada`). Libere só para a sessão atual:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
```

Também dá para rodar sem ativar: `.\venv\Scripts\python.exe src\chat.py`.

**Acentos trocados no terminal (`Ã§`, `�`).** Acontece no Git Bash do Windows com entrada ou saída redirecionada. No console do PowerShell os acentos saem certos. No Git Bash, rode com UTF-8:

```bash
PYTHONIOENCODING=utf-8 python src/chat.py
```

## Limitações

- **Perguntas de agregação** ("quais empresas foram fundadas em 1931?", "qual a maior empresa?", "quantas empresas...") não funcionam bem. A busca devolve os 10 trechos mais parecidos com a pergunta, e a busca semântica não filtra por valor. No PDF, 13 empresas foram fundadas em 1931, uma em cada página. Os 10 trechos recuperados trouxeram só 1 ou 2 delas, conforme a formulação da pergunta, e a resposta ficou incompleta. Perguntas sobre uma empresa citada pelo nome funcionam bem. Ver o [ADR 0007](docs/adr/0007-recuperacao.md).
- **Sem memória de conversa.** "E o faturamento dela?" não sabe a quem "dela" se refere.
- **O idioma da resposta não é garantido.** O prompt do enunciado não define idioma, e o `gpt-6-luna` respondeu em inglês numa das execuções.
- **Respostas variam na forma.** O `gpt-6-luna` só aceita a `temperature` padrão, então a mesma pergunta pode vir como "R$ 10.000.000,00" ou "O faturamento foi de R$ 10.000.000,00".

## Decisões de arquitetura

As decisões de implementação, com contexto, alternativas e consequências, estão em [`docs/adr/`](docs/adr/README.md).
