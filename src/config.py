"""Configuração compartilhada por ingest.py, search.py e chat.py.

Lê o .env, escolhe o provedor (OpenAI ou Gemini), valida as variáveis e
monta embeddings, modelo de chat e o PGVector. Ver docs/adr/0003.
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Optional

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent

DEFAULT_DATABASE_URL = "postgresql+psycopg://postgres:postgres@localhost:5432/rag"
DEFAULT_COLLECTION_BASE = "documentos"
DEFAULT_PDF = "document.pdf"
DEFAULT_TEMPERATURE = 0.0
DEFAULT_REASONING_EFFORT = "low"

PROVIDERS = {
    "openai": {
        "key_var": "OPENAI_API_KEY",
        "embedding_var": "OPENAI_EMBEDDING_MODEL",
        "chat_var": "OPENAI_CHAT_MODEL",
        "embedding_default": "text-embedding-3-small",
        "chat_default": "gpt-6-luna",
    },
    "gemini": {
        "key_var": "GOOGLE_API_KEY",
        "embedding_var": "GOOGLE_EMBEDDING_MODEL",
        "chat_var": "GOOGLE_CHAT_MODEL",
        "embedding_default": "models/gemini-embedding-001",
        "chat_default": "gemini-3.5-flash-lite",
    },
}
REASONING_EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
TRUTHY = {"1", "true", "yes", "on", "sim", "s"}

# Modelos de raciocínio da OpenAI recusam temperature diferente do padrão.
_OPENAI_REASONING = re.compile(r"^(o\d|gpt-5|gpt-6)")
# No Gemini, a temperature é ignorada a partir da geração 3.5 (Flash-Lite) e 3.6.
_GEMINI_VERSION = re.compile(r"gemini-(\d+)(?:\.(\d+))?")


def short_error(exc: BaseException) -> str:
    """Tipo e primeira linha da mensagem (as do Google trazem o objeto de quota inteiro)."""
    linhas = str(exc).strip().splitlines()
    return f"{type(exc).__name__}: {linhas[0] if linhas else ''}".rstrip(": ")


def saida_tolerante() -> None:
    """Com a saída redirecionada no Windows (cp1252), um caractere fora do encoding
    viraria UnicodeEncodeError e derrubaria o script. Troca o caractere por '?'."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


class ConfigError(Exception):
    """Configuração inválida. Reúne todos os problemas encontrados."""

    def __init__(self, problems: list[str]):
        self.problems = list(problems)
        linhas = "\n".join(f"  - {p}" for p in self.problems)
        super().__init__(f"Configuração inválida no .env:\n{linhas}")


@dataclass(frozen=True)
class Settings:
    provider: str
    api_key_var: str
    embedding_model: str
    chat_model: str
    temperature: float
    reasoning_effort: Optional[str]
    database_url: str
    collection_base: str
    pdf_path: Path
    debug: bool
    api_key: str = field(repr=False)


def _get(env: Mapping[str, str], name: str, default: str = "") -> str:
    """Valor da variável sem espaços. Vazio conta como ausente."""
    value = (env.get(name) or "").strip()
    return value or default


def _resolve_provider(env: Mapping[str, str], problems: list[str]) -> Optional[str]:
    raw = _get(env, "LLM_PROVIDER", "auto").lower()
    if raw in PROVIDERS:
        if not _get(env, PROVIDERS[raw]["key_var"]):
            problems.append(f"{PROVIDERS[raw]['key_var']} vazia (LLM_PROVIDER={raw}).")
        return raw
    if raw != "auto":
        problems.append(f"LLM_PROVIDER inválido: '{raw}'. Use auto, openai ou gemini.")
        return None
    for name, spec in PROVIDERS.items():
        if _get(env, spec["key_var"]):
            return name
    problems.append("Nenhuma chave de API: preencha OPENAI_API_KEY ou GOOGLE_API_KEY.")
    return None


def _resolve_pdf(raw: str) -> Path:
    path = Path(raw) if raw else Path(DEFAULT_PDF)
    return path if path.is_absolute() else ROOT_DIR / path


def load_settings(
    env: Optional[Mapping[str, str]] = None, *, require_pdf: bool = False
) -> Settings:
    """Lê e valida a configuração.

    Sem `env`, carrega o .env e usa os.environ. Lança ConfigError com a lista
    completa de problemas, para o usuário corrigir tudo de uma vez.
    """
    if env is None:
        load_dotenv(ROOT_DIR / ".env")
        env = os.environ

    problems: list[str] = []
    provider = _resolve_provider(env, problems)

    temperature = DEFAULT_TEMPERATURE
    raw_temperature = _get(env, "LLM_TEMPERATURE")
    if raw_temperature:
        try:
            temperature = float(raw_temperature.replace(",", "."))
        except ValueError:
            problems.append(f"LLM_TEMPERATURE não é um número: '{raw_temperature}'.")

    effort = _get(env, "OPENAI_REASONING_EFFORT", DEFAULT_REASONING_EFFORT).lower()
    if effort not in REASONING_EFFORTS:
        problems.append(
            f"OPENAI_REASONING_EFFORT inválido: '{effort}'. Use {', '.join(REASONING_EFFORTS)}."
        )

    pdf_path = _resolve_pdf(_get(env, "PDF_PATH"))
    if require_pdf and not pdf_path.is_file():
        problems.append(f"PDF_PATH: arquivo não encontrado: {pdf_path}")

    if problems:
        raise ConfigError(problems)

    spec = PROVIDERS[provider]
    return Settings(
        provider=provider,
        api_key_var=spec["key_var"],
        api_key=_get(env, spec["key_var"]),
        embedding_model=_get(env, spec["embedding_var"], spec["embedding_default"]),
        chat_model=_get(env, spec["chat_var"], spec["chat_default"]),
        temperature=temperature,
        reasoning_effort=effort,
        database_url=_get(env, "DATABASE_URL", DEFAULT_DATABASE_URL),
        collection_base=_get(env, "PG_VECTOR_COLLECTION_NAME", DEFAULT_COLLECTION_BASE),
        pdf_path=pdf_path,
        debug=_get(env, "DEBUG").lower() in TRUTHY,
    )


# --- modelos ----------------------------------------------------------------


def accepts_temperature(provider: str, model: str) -> bool:
    """Se o modelo aceita temperature definida pelo usuário."""
    model = model.lower().removeprefix("models/")
    if provider == "openai":
        return not _OPENAI_REASONING.match(model)
    match = _GEMINI_VERSION.match(model)
    if not match:
        return True
    version = (int(match.group(1)), int(match.group(2) or 0))
    return version < (3, 5)


def chat_model_kwargs(settings: Settings) -> dict[str, Any]:
    """Parâmetros do modelo de chat, sem os que o modelo recusa ou ignora."""
    kwargs: dict[str, Any] = {"model": settings.chat_model}
    if accepts_temperature(settings.provider, settings.chat_model):
        kwargs["temperature"] = settings.temperature
    elif settings.provider == "openai":
        kwargs["reasoning_effort"] = settings.reasoning_effort
    return kwargs


def get_embeddings(settings: Settings):
    if settings.provider == "openai":
        from langchain_openai import OpenAIEmbeddings

        return OpenAIEmbeddings(model=settings.embedding_model, api_key=settings.api_key)
    from langchain_google_genai import GoogleGenerativeAIEmbeddings

    # REST em vez do gRPC padrão: o construtor do 2.1.9 sempre abre um canal
    # grpc_asyncio (nunca usado aqui), e a destruição dele no encerramento do
    # Python imprime um traceback do grpcio ("... no attribute 'POLLER'").
    return GoogleGenerativeAIEmbeddings(
        model=settings.embedding_model, google_api_key=settings.api_key, transport="rest"
    )


def get_chat_model(settings: Settings):
    kwargs = chat_model_kwargs(settings)
    if settings.provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(api_key=settings.api_key, **kwargs)
    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(google_api_key=settings.api_key, **kwargs)


# --- PGVector ---------------------------------------------------------------


def collection_name(settings: Settings) -> str:
    """Uma collection por modelo de embedding: documentos_text_embedding_3_small."""
    model = settings.embedding_model.lower().removeprefix("models/")
    slug = re.sub(r"[^a-z0-9]+", "_", model).strip("_")
    return f"{settings.collection_base}_{slug}"


def get_vector_store(
    settings: Settings,
    embeddings,
    *,
    pre_delete: bool = False,
    collection_metadata: Optional[dict] = None,
):
    """PGVector da collection do modelo atual. pre_delete=True apaga só ela."""
    from langchain_postgres import PGVector

    return PGVector(
        embeddings=embeddings,
        collection_name=collection_name(settings),
        connection=settings.database_url,
        use_jsonb=True,
        pre_delete_collection=pre_delete,
        collection_metadata=collection_metadata,
    )


def _engine(settings: Settings):
    from sqlalchemy import create_engine

    return create_engine(settings.database_url)


def read_collection_metadata(settings: Settings) -> Optional[dict]:
    """cmetadata da collection, ou None se a tabela ou a collection não existir."""
    from sqlalchemy import text

    engine = _engine(settings)
    try:
        with engine.connect() as conn:
            if conn.execute(text("SELECT to_regclass('langchain_pg_collection')")).scalar() is None:
                return None
            row = conn.execute(
                text("SELECT cmetadata FROM langchain_pg_collection WHERE name = :n"),
                {"n": collection_name(settings)},
            ).first()
    finally:
        engine.dispose()
    if row is None:
        return None
    return row[0] or {}


def collection_stats(settings: Settings) -> tuple[int, Optional[int]]:
    """Vetores gravados na collection e a dimensão deles: (0, None) se vazia ou inexistente."""
    from sqlalchemy import text

    engine = _engine(settings)
    try:
        with engine.connect() as conn:
            if conn.execute(text("SELECT to_regclass('langchain_pg_embedding')")).scalar() is None:
                return 0, None
            total, dim = conn.execute(
                text(
                    "SELECT count(e.id), max(vector_dims(e.embedding)) "
                    "FROM langchain_pg_collection c "
                    "LEFT JOIN langchain_pg_embedding e ON e.collection_id = c.uuid "
                    "WHERE c.name = :n"
                ),
                {"n": collection_name(settings)},
            ).one()
    finally:
        engine.dispose()
    return int(total), dim


def write_collection_metadata(settings: Settings, data: dict) -> int:
    """Substitui o cmetadata da collection. Devolve o número de linhas alteradas."""
    from sqlalchemy import text

    engine = _engine(settings)
    try:
        with engine.begin() as conn:
            result = conn.execute(
                text("UPDATE langchain_pg_collection SET cmetadata = CAST(:d AS json) WHERE name = :n"),
                {"d": json.dumps(data, ensure_ascii=False), "n": collection_name(settings)},
            )
    finally:
        engine.dispose()
    return result.rowcount
