# ADR 0002: manter as versões fixadas do repositório base e usar Python 3.11

- **Status:** Aceito (2026-11-30)

## Contexto

O `requirements.txt` do repositório base fixa versões de 2025: `langchain` 0.3.27, `langchain-postgres` 0.0.15, `langchain-openai` 0.3.30, `langchain-google-genai` 2.1.9, `pypdf` 6.0.0, `tenacity` 9.1.2 e `numpy` 2.3.2, entre outras. Versões recentes do Python podem não ter wheels prontos para todas elas, e a instalação passaria a exigir compilação.

## Decisão

- O `requirements.txt` fica **como veio** do repositório base. Nenhum pacote foi trocado ou acrescentado.
- O ambiente virtual usa **Python 3.11**. Com ele, `pip install -r requirements.txt` instalou todas as versões fixadas sem erro.
- As dependências só de desenvolvimento ficam em `requirements-dev.txt`, que inclui o `requirements.txt` e acrescenta `pytest==8.4.1`.

## Alternativas consideradas

- **Atualizar as bibliotecas.** Daria acesso a modelos mais novos (por exemplo, o `gemini-embedding-2`, que o SDK 2.1.9 não suporta; ver o ADR 0008), mas afastaria o projeto do ambiente que quem corrige espera e exigiria revalidar as APIs do LangChain.
- **Usar o Python padrão da máquina (3.14).** Arriscado pela falta de wheels para as versões fixadas.

## Consequências

- O README pede Python 3.11 e mostra o comando para cada sistema (`python3.11 -m venv venv` e `py -3.11 -m venv venv`).
- Algumas limitações dos SDKs fixados viram decisões explícitas: a `temperature` padrão que o SDK do Gemini sempre envia (ADR 0008) e o transporte REST nos embeddings do Gemini (ADR 0010).
- O `pytest` não entra no `requirements.txt` de execução.
