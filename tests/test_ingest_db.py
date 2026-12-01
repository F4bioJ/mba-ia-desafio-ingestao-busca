"""Ingestão completa contra o Postgres do docker compose, com embeddings falsos.

Cobre o que os fakes do test_ingest.py não pegam: o upsert por ID do
langchain_pg_embedding, cuja chave primária é global (não por collection).
Pulados quando o banco não responde.
"""

import uuid

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding
from sqlalchemy import create_engine, text

import ingest
from config import collection_stats, get_vector_store, load_settings, read_collection_metadata

pytestmark = pytest.mark.integration


def _settings(base):
    return load_settings(env={"OPENAI_API_KEY": "sk-fake", "PG_VECTOR_COLLECTION_NAME": base})


@pytest.fixture
def duas_collections(monkeypatch):
    sufixo = uuid.uuid4().hex[:8]
    criadas = [_settings(f"pytest_a_{sufixo}"), _settings(f"pytest_b_{sufixo}")]
    try:
        engine = create_engine(criadas[0].database_url, connect_args={"connect_timeout": 2})
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        engine.dispose()
    except Exception as exc:  # banco fora do ar
        pytest.skip(f"Postgres indisponível: {exc.__class__.__name__}")

    monkeypatch.setattr(ingest, "get_embeddings", lambda s: DeterministicFakeEmbedding(size=8))
    yield criadas
    for s in criadas:
        get_vector_store(s, DeterministicFakeEmbedding(size=8)).delete_collection()


def test_mesma_ingestao_em_duas_collections_nao_se_sobrescreve(monkeypatch, duas_collections):
    """Trocar só PG_VECTOR_COLLECTION_NAME não pode esvaziar a collection nova."""
    a, b = duas_collections
    for s in (a, b):
        monkeypatch.setattr(ingest, "load_settings", lambda s=s, **_: s)
        assert ingest.ingest_pdf() == 0

    meta_a, meta_b = read_collection_metadata(a), read_collection_metadata(b)
    assert meta_a["status"] == meta_b["status"] == "complete"
    assert collection_stats(a) == (meta_a["chunk_count"], 8)
    assert collection_stats(b) == (meta_b["chunk_count"], 8)
    assert meta_a["chunk_count"] > 0
