"""Busca semântica e chain de resposta.

Uso direto: python -c "from search import search_prompt; print(search_prompt('...'))"
(com src/ no PYTHONPATH). O chat.py usa search_prompt() para obter a chain.

Vetoriza a pergunta, busca os 10 trechos mais próximos no PGVector, monta o
PROMPT_TEMPLATE do enunciado (sem alterações) e devolve a resposta do LLM.
"""

from __future__ import annotations

import sys
from typing import Callable, Optional

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import PromptTemplate
from langchain_core.runnables import RunnableLambda, RunnablePassthrough

from config import (
    ConfigError,
    collection_name,
    get_chat_model,
    get_embeddings,
    get_vector_store,
    load_settings,
    read_collection_metadata,
)

PROMPT_TEMPLATE = """
CONTEXTO:
{contexto}

REGRAS:
- Responda somente com base no CONTEXTO.
- Se a informação não estiver explicitamente no CONTEXTO, responda:
  "Não tenho informações necessárias para responder sua pergunta."
- Nunca invente ou use conhecimento externo.
- Nunca produza opiniões ou interpretações além do que está escrito.

EXEMPLOS DE PERGUNTAS FORA DO CONTEXTO:
Pergunta: "Qual é a capital da França?"
Resposta: "Não tenho informações necessárias para responder sua pergunta."

Pergunta: "Quantos clientes temos em 2024?"
Resposta: "Não tenho informações necessárias para responder sua pergunta."

Pergunta: "Você acha isso bom ou ruim?"
Resposta: "Não tenho informações necessárias para responder sua pergunta."

PERGUNTA DO USUÁRIO:
{pergunta}

RESPONDA A "PERGUNTA DO USUÁRIO"
"""

PREVIEW_CHARS = 160
FRASE_PADRAO = "Não tenho informações necessárias para responder sua pergunta."
_ASPAS = "\"'“”‘’"


def normalizar_resposta(texto: str) -> str:
    """Tira espaços das pontas e, se o miolo for a frase padrão, as aspas em volta dela.

    O prompt mostra a frase entre aspas e o modelo às vezes as repete; o enunciado
    pede a frase exata. Qualquer outra resposta passa intacta (fora os espaços).
    """
    texto = texto.strip()
    if texto.strip(_ASPAS).strip() == FRASE_PADRAO:
        return FRASE_PADRAO
    return texto


def build_chain(store, llm, k: int = 10, on_results: Optional[Callable[[list], None]] = None):
    """Chain LCEL: busca k trechos, monta o PROMPT_TEMPLATE, chama o LLM e devolve o texto
    normalizado (normalizar_resposta).

    `on_results` recebe os pares (Document, score) de cada busca (gancho do debug).
    """

    def retrieve(pergunta: str) -> str:
        resultados = store.similarity_search_with_score(pergunta, k=k)
        if on_results:
            on_results(resultados)
        return "\n\n".join(doc.page_content for doc, _ in resultados)

    return (
        {"contexto": RunnableLambda(retrieve), "pergunta": RunnablePassthrough()}
        | PromptTemplate.from_template(PROMPT_TEMPLATE)
        | llm
        | StrOutputParser()
        | RunnableLambda(normalizar_resposta)
    )


def _pagina(metadata: dict) -> str:
    if metadata.get("page_label"):
        return str(metadata["page_label"])
    if isinstance(metadata.get("page"), int):
        return str(metadata["page"] + 1)
    return "?"


def format_results(resultados) -> str:
    """Trechos recuperados com rank, score (distância cosseno), página e início do texto."""
    linhas = [
        f"[debug] {len(resultados)} trechos recuperados "
        "(score = distância cosseno: menor é mais próximo)"
    ]
    for rank, (doc, score) in enumerate(resultados, start=1):
        texto = " | ".join(l.strip() for l in doc.page_content.splitlines() if l.strip())
        if len(texto) > PREVIEW_CHARS:
            texto = texto[:PREVIEW_CHARS].rstrip() + "..."
        linhas.append(f"  #{rank:<2} score {score:.4f}  pág. {_pagina(doc.metadata)}  {texto}")
    return "\n".join(linhas)


def _print_results(resultados) -> None:
    print(format_results(resultados) + "\n")


def _erro(mensagem: str) -> None:
    print(mensagem, file=sys.stderr)


def search_prompt(question=None, debug=None):
    """Monta a chain de busca e resposta (ver docs/adr/0006).

    Sem `question`, devolve a chain (chat.py chama `chain.invoke(pergunta)`).
    Com `question`, devolve a resposta já pronta. Em qualquer erro de
    inicialização, imprime o motivo e devolve None.
    """
    try:
        settings = load_settings()
    except ConfigError as exc:
        _erro(str(exc))
        return None

    nome = collection_name(settings)
    try:
        metadata = read_collection_metadata(settings)
    except Exception as exc:
        _erro(
            f"Não foi possível acessar o banco ({type(exc).__name__}: {exc}).\n"
            "Confira se o Postgres está no ar (docker compose up -d) e a DATABASE_URL."
        )
        return None

    if not metadata or metadata.get("status") != "complete":
        situacao = "vazia" if not metadata else "incompleta (ingestão interrompida)"
        _erro(
            f"Base {situacao} para o modelo {settings.provider} / {settings.embedding_model} "
            f"(collection {nome}). Rode `python src/ingest.py`."
        )
        return None

    if debug is None:
        debug = settings.debug
    try:
        embeddings = get_embeddings(settings)
        store = get_vector_store(settings, embeddings)
        llm = get_chat_model(settings)
    except Exception as exc:
        _erro(f"Falha ao iniciar o provedor {settings.provider} ({type(exc).__name__}: {exc}).")
        return None

    chain = build_chain(store, llm, on_results=_print_results if debug else None)
    if question is None:
        return chain
    return chain.invoke(question).strip()