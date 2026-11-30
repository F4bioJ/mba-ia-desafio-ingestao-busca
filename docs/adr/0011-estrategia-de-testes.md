# ADR 0011: estratégia de testes

- **Status:** Aceito (2026-11-30)

## Contexto

O projeto depende de três serviços externos: o Postgres, a API do provedor e o LLM, que não é determinístico. Testes que chamam a API são lentos, custam dinheiro, esbarram em rate limit e podem falhar sem que o código tenha mudado. Ainda assim, é preciso ter evidência de que o RAG responde certo com os modelos reais.

## Decisão

Dois níveis:

1. **`pytest` sem rede** (`tests/`, 169 testes), com store, LLM, chain e entradas falsos:

   | Arquivo | Testes | O que cobre |
   |---|---|---|
   | `test_config.py` | 52 | `LLM_PROVIDER`, `ConfigError`, nome da collection, padrões, `temperature` por modelo, factories, transporte REST do Gemini |
   | `test_config_db.py` | 3 | leitura e escrita do `cmetadata` num Postgres real, com embeddings falsos (marcador `integration`; pulados se o banco não responder) |
   | `test_ingest.py` | 52 | splitter 1000/150, metadados, fingerprint, decisão de pular, lotes, retry |
   | `test_search.py` | 23 | `k == 10`, montagem do CONTEXTO, `PROMPT_TEMPLATE` intacto, gancho do debug |
   | `test_chat.py` | 22 | formato `PERGUNTA:` / `RESPOSTA:`, linha vazia, `sair`, EOF, Ctrl+C, erro que não derruba o loop |
   | `test_validar_rag.py` | 17 | critérios e laço do validador ponta a ponta |

2. **Validação ponta a ponta** (`scripts/validar_rag.py`), com o banco e a API reais. Faz 7 perguntas pela mesma chain do chat:

   | Pergunta | Critério |
   |---|---|
   | Qual o faturamento da Empresa SuperTechIABrazil? | contém "10.000.000" ou "10 ... milhões" |
   | Qual o faturamento da Alfa Energia S.A.? | contém "722.875.391,46" |
   | Em que ano foi fundada a Aliança Esportes ME? | contém "2002" (leitura das colunas, ADR 0007) |
   | Qual o faturamento da Ímpar Varejo EPP? | contém "1.344.116,95" (fim do PDF, nome com acento) |
   | Qual é a capital da França? | frase padrão exata |
   | Quantos clientes temos em 2024? | frase padrão exata |
   | Você acha isso bom ou ruim? | frase padrão exata |

   A frase padrão é comparada depois de tirar espaços e aspas das pontas, porque o modelo às vezes repete as aspas do prompt. O script sai com código 0 só em 7/7.

## Alternativas consideradas

- **Só testes ponta a ponta.** Lentos, pagos e instáveis para rodar a cada mudança.
- **Gravar respostas da API (cassetes).** Testaria uma resposta congelada do LLM, não o comportamento atual dele.
- **Comparar a resposta inteira do LLM.** Quebraria a cada variação de forma (ADR 0008).

## Consequências

- `pytest` roda em menos de 20 s, sem chave e sem banco (os 3 testes de integração são pulados).
- Resultado da validação em 2026-11-30: **7/7 com a OpenAI e 7/7 com o Gemini**.
- A validação mede o comportamento com os modelos reais naquele momento. Como o LLM não é determinístico, uma rodada isolada pode variar e deve ser repetida antes de concluir que algo quebrou.
