"""Testes de integração do config.py com o Postgres do docker compose.

Usam embeddings falsos (sem API) e uma collection temporária. São pulados
quando o banco não responde, então o `pytest` continua rodando sem Docker.
"""

import uuid

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding
from sqlalchemy import create_engine, text

from config import (
    collection_name,
    collection_stats,
    get_vector_store,
    load_settings,
    read_collection_metadata,
    write_collection_metadata,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def settings():
    s = load_settings(
        env={
            "OPENAI_API_KEY": "sk-fake",
            "PG_VECTOR_COLLECTION_NAME": f"pytest_{uuid.uuid4().hex[:8]}",
        }
    )
    try:
        engine = create_engine(s.database_url, connect_args={"connect_timeout": 2})
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        engine.dispose()
    except Exception as exc:  # banco fora do ar
        pytest.skip(f"Postgres indisponível: {exc.__class__.__name__}")
    return s


def test_collection_inexistente_devolve_none(settings):
    assert read_collection_metadata(settings) is None


def test_grava_e_le_o_cmetadata_da_collection(settings):
    store = get_vector_store(
        settings,
        DeterministicFakeEmbedding(size=8),
        pre_delete=True,
        collection_metadata={"status": "incomplete", "fingerprint": "abc"},
    )
    try:
        assert read_collection_metadata(settings) == {"status": "incomplete", "fingerprint": "abc"}

        atualizado = {"status": "complete", "fingerprint": "abc", "chunk_count": 3}
        assert write_collection_metadata(settings, atualizado) == 1
        assert read_collection_metadata(settings) == atualizado
    finally:
        store.delete_collection()
    assert read_collection_metadata(settings) is None


def test_nome_da_collection_no_banco(settings):
    store = get_vector_store(settings, DeterministicFakeEmbedding(size=8))
    try:
        engine = create_engine(settings.database_url)
        with engine.connect() as conn:
            nomes = conn.execute(text("SELECT name FROM langchain_pg_collection")).scalars().all()
        engine.dispose()
        assert collection_name(settings) in nomes
    finally:
        store.delete_collection()


def test_collection_stats_conta_vetores_e_dimensao(settings):
    assert collection_stats(settings) == (0, None)  # collection inexistente
    store = get_vector_store(settings, DeterministicFakeEmbedding(size=8))
    try:
        assert collection_stats(settings) == (0, None)  # existe, mas vazia
        store.add_texts(["a", "b", "c"], ids=["x-1", "x-2", "x-3"])
        assert collection_stats(settings) == (3, 8)
    finally:
        store.delete_collection()
