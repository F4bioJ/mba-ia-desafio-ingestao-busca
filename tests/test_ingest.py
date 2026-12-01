"""Testes da ingestão, sem rede e sem banco (fakes no lugar do PGVector e da API)."""

from pathlib import Path

import pytest
from langchain_core.documents import Document
from langchain_core.embeddings import DeterministicFakeEmbedding
from tenacity import wait_none

import ingest
from config import collection_name, load_settings
from ingest import (
    BATCH_SIZE,
    add_in_batches,
    batched,
    chunk_ids,
    compute_fingerprint,
    enrich_chunks,
    file_sha256,
    is_transient,
    make_splitter,
    retry_after,
    short_error,
    should_skip,
    wait_seconds,
)

ROOT_DIR = Path(__file__).resolve().parent.parent


# --- splitter ---------------------------------------------------------------


def linhas_sinteticas(n=120):
    return "\n".join(f"Empresa Exemplo {i:04d} Ltda R$ {i * 1000:,}.00 {1900 + i % 120}" for i in range(n))


def test_splitter_usa_1000_e_150():
    splitter = make_splitter()
    assert splitter._chunk_size == 1000
    assert splitter._chunk_overlap == 150


def test_nenhum_chunk_passa_de_1000_caracteres():
    chunks = make_splitter().split_text(linhas_sinteticas())
    assert len(chunks) > 3
    assert all(len(c) <= 1000 for c in chunks)


def test_chunks_consecutivos_tem_overlap():
    chunks = make_splitter().split_text(linhas_sinteticas())
    for anterior, seguinte in zip(chunks, chunks[1:]):
        primeira_linha = seguinte.splitlines()[0]
        assert primeira_linha in anterior


def test_splitter_nao_corta_linhas_curtas_no_meio():
    texto = linhas_sinteticas()
    linhas = set(texto.splitlines())
    for chunk in make_splitter().split_text(texto):
        assert all(linha in linhas for linha in chunk.splitlines())


# --- metadados --------------------------------------------------------------


def test_enrich_chunks_acrescenta_os_metadados_e_remove_os_vazios():
    chunks = [
        Document(
            page_content="a",
            metadata={"source": "C:/x/document.pdf", "page": 0, "creationdate": "", "title": None},
        ),
        Document(page_content="b", metadata={"source": "C:/x/document.pdf", "page": 1}),
    ]
    out = enrich_chunks(
        chunks,
        source="document.pdf",
        provider="openai",
        embedding_model="text-embedding-3-small",
        pdf_sha256="f" * 64,
        ingested_at="2026-11-30T12:00:00+00:00",
    )
    assert [d.page_content for d in out] == ["a", "b"]
    assert out[0].metadata == {
        "source": "document.pdf",
        "page": 0,
        "chunk_index": 0,
        "embedding_provider": "openai",
        "embedding_model": "text-embedding-3-small",
        "ingested_at": "2026-11-30T12:00:00+00:00",
        "pdf_sha256": "f" * 64,
    }
    assert out[1].metadata["chunk_index"] == 1
    assert out[1].metadata["page"] == 1


def test_enrich_chunks_nao_altera_os_documentos_originais():
    original = Document(page_content="a", metadata={"page": 0, "vazio": ""})
    enrich_chunks(
        [original], source="d.pdf", provider="gemini", embedding_model="m",
        pdf_sha256="0" * 64, ingested_at="t",
    )
    assert original.metadata == {"page": 0, "vazio": ""}


def test_nenhum_metadado_vazio():
    docs = [Document(page_content="x", metadata={"a": "", "b": [], "c": {}, "d": "  ", "page": 0})]
    meta = enrich_chunks(
        docs, source="d.pdf", provider="openai", embedding_model="m",
        pdf_sha256="0" * 64, ingested_at="t",
    )[0].metadata
    assert not {"a", "b", "c", "d"} & meta.keys()
    assert meta["page"] == 0


# --- fingerprint ------------------------------------------------------------


def test_file_sha256(tmp_path):
    arquivo = tmp_path / "x.bin"
    arquivo.write_bytes(b"abc")
    assert file_sha256(arquivo) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_fingerprint_estavel_para_a_mesma_entrada():
    a = compute_fingerprint("sha", "openai", "text-embedding-3-small", "documentos_x")
    b = compute_fingerprint("sha", "openai", "text-embedding-3-small", "documentos_x")
    assert a == b and len(a) == 64


@pytest.mark.parametrize(
    "mudanca",
    [
        {"pdf_sha256": "outro"},
        {"provider": "gemini"},
        {"embedding_model": "text-embedding-3-large"},
        {"chunk_size": 800},
        {"chunk_overlap": 100},
        {"collection": "outra_collection"},  # IDs únicos entre collections (a PK do id é global)
    ],
)
def test_fingerprint_muda_quando_a_entrada_muda(mudanca):
    base = dict(
        pdf_sha256="sha",
        provider="openai",
        embedding_model="text-embedding-3-small",
        collection="documentos_text_embedding_3_small",
    )
    assert compute_fingerprint(**base) != compute_fingerprint(**{**base, **mudanca})


# --- decisão de pular -------------------------------------------------------


def test_pula_quando_completo_e_com_o_mesmo_fingerprint():
    assert should_skip({"status": "complete", "fingerprint": "fp"}, "fp", force=False) is True


@pytest.mark.parametrize(
    "metadata, fingerprint, force",
    [
        (None, "fp", False),
        ({}, "fp", False),
        ({"status": "incomplete", "fingerprint": "fp"}, "fp", False),
        ({"status": "complete", "fingerprint": "outro"}, "fp", False),
        ({"status": "complete", "fingerprint": "fp"}, "fp", True),
    ],
)
def test_refaz_nos_demais_casos(metadata, fingerprint, force):
    assert should_skip(metadata, fingerprint, force=force) is False


# --- lotes e IDs ------------------------------------------------------------


def test_lotes_de_20():
    assert BATCH_SIZE == 20
    lotes = batched(list(range(45)), 20)
    assert [len(l) for l in lotes] == [20, 20, 5]
    assert sum(lotes, []) == list(range(45))


def test_ids_deterministicos():
    assert chunk_ids("abcdef0123456789", 3) == ["abcdef01-0000", "abcdef01-0001", "abcdef01-0002"]


class FakeStore:
    def __init__(self, falhas=()):
        self.falhas = list(falhas)
        self.chamadas = []

    def add_documents(self, docs, ids):
        self.chamadas.append(list(ids))
        if self.falhas:
            raise self.falhas.pop(0)
        return ids

    def gravados(self):
        return sum(len(c) for c in self.chamadas)


class HttpError(Exception):
    def __init__(self, status_code):
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


def docs(n):
    return [Document(page_content=str(i)) for i in range(n)]


def test_add_in_batches_envia_lotes_com_os_ids_certos():
    store = FakeStore()
    progresso = []
    add_in_batches(
        store, docs(45), chunk_ids("f" * 8, 45),
        on_batch=lambda i, total: progresso.append((i, total)), wait=wait_none(),
    )
    assert [len(c) for c in store.chamadas] == [20, 20, 5]
    assert store.chamadas[2][-1] == "ffffffff-0044"
    assert progresso == [(1, 3), (2, 3), (3, 3)]


def test_add_in_batches_repete_erro_transitorio():
    store = FakeStore(falhas=[HttpError(429), HttpError(503)])
    add_in_batches(store, docs(5), chunk_ids("f" * 8, 5), wait=wait_none())
    assert len(store.chamadas) == 3


def test_add_in_batches_nao_repete_erro_permanente():
    store = FakeStore(falhas=[HttpError(401)])
    with pytest.raises(HttpError):
        add_in_batches(store, docs(5), chunk_ids("f" * 8, 5), wait=wait_none())
    assert len(store.chamadas) == 1


def test_add_in_batches_desiste_depois_de_5_tentativas():
    store = FakeStore(falhas=[HttpError(429)] * 10)
    with pytest.raises(HttpError):
        add_in_batches(store, docs(5), chunk_ids("f" * 8, 5), wait=wait_none())
    assert len(store.chamadas) == 5


# --- erros transitórios -----------------------------------------------------


@pytest.mark.parametrize("status", [408, 429, 500, 502, 503, 504])
def test_status_transitorios(status):
    assert is_transient(HttpError(status)) is True


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_status_permanentes(status):
    assert is_transient(HttpError(status)) is False


def test_timeout_e_conexao_sao_transitorios():
    assert is_transient(TimeoutError()) is True
    assert is_transient(ConnectionError()) is True


def test_erro_do_google_embrulhado_e_reconhecido_pela_causa():
    from google.api_core.exceptions import ResourceExhausted
    from langchain_google_genai._common import GoogleGenerativeAIError

    try:
        try:
            raise ResourceExhausted("quota")
        except ResourceExhausted as e:
            raise GoogleGenerativeAIError("Error embedding content: quota") from e
    except GoogleGenerativeAIError as embrulhado:
        assert is_transient(embrulhado) is True


MENSAGEM_429_GEMINI = (
    "Error embedding content: 429 You exceeded your current quota, please check your plan.\n"
    "* Quota exceeded for metric: generativelanguage.googleapis.com/embed_content_free_tier_tokens\n"
    "Please retry in 44.553266018s. [links {\n  description: \"x\"\n}\n, retry_delay {\n  seconds: 44\n}\n]"
)


def test_retry_after_le_a_dica_do_servidor():
    assert retry_after(Exception(MENSAGEM_429_GEMINI)) == pytest.approx(44.553266018)


def test_retry_after_procura_na_causa():
    try:
        try:
            raise ValueError(MENSAGEM_429_GEMINI)
        except ValueError as e:
            raise RuntimeError("embrulho") from e
    except RuntimeError as embrulhado:
        assert retry_after(embrulhado) == pytest.approx(44.553266018)


def test_retry_after_sem_dica():
    assert retry_after(HttpError(503)) is None


def test_espera_usa_a_dica_do_servidor_com_folga():
    assert wait_seconds(Exception(MENSAGEM_429_GEMINI), attempt=1) == pytest.approx(45.553266018)


def test_espera_tem_teto():
    assert wait_seconds(Exception("Please retry in 300s."), attempt=1) == 90


def test_espera_exponencial_sem_dica():
    assert [wait_seconds(HttpError(503), attempt=n) for n in (1, 2, 3, 4, 5, 6)] == [2, 4, 8, 16, 30, 30]


def test_resumo_do_erro_fica_na_primeira_linha():
    assert short_error(Exception(MENSAGEM_429_GEMINI)) == (
        "Exception: Error embedding content: 429 You exceeded your current quota, please check your plan."
    )


def test_erro_da_openai_com_code_textual_nao_quebra():
    erro = ValueError("x")
    erro.code = "unsupported_value"
    assert is_transient(erro) is False


# --- fluxo completo com fakes -----------------------------------------------


@pytest.fixture
def settings():
    return load_settings(env={"OPENAI_API_KEY": "sk-fake"})


def test_pula_sem_instanciar_o_store(monkeypatch, settings, capsys):
    fp = compute_fingerprint(
        file_sha256(settings.pdf_path), "openai", settings.embedding_model, collection_name(settings)
    )
    monkeypatch.setattr(ingest, "load_settings", lambda **_: settings)
    monkeypatch.setattr(
        ingest, "read_collection_metadata",
        lambda s: {"status": "complete", "fingerprint": fp, "chunk_count": 50},
    )

    def proibido(*a, **k):
        raise AssertionError("o store não pode ser criado quando a ingestão pula")

    monkeypatch.setattr(ingest, "get_vector_store", proibido)
    monkeypatch.setattr(ingest, "get_embeddings", proibido)

    assert ingest.ingest_pdf() == 0
    assert "Nada a fazer" in capsys.readouterr().out


def test_ingestao_completa_com_fakes(monkeypatch, settings, capsys):
    store = FakeStore()
    criacao = {}
    gravado = []

    def fake_store(s, embeddings, *, pre_delete=False, collection_metadata=None):
        criacao.update(pre_delete=pre_delete, metadata=dict(collection_metadata))
        return store

    monkeypatch.setattr(ingest, "load_settings", lambda **_: settings)
    monkeypatch.setattr(ingest, "read_collection_metadata", lambda s: None)
    # Embeddings de 4 dimensões e banco dizendo 8: a dimensão gravada tem de vir do banco.
    monkeypatch.setattr(ingest, "get_embeddings", lambda s: DeterministicFakeEmbedding(size=4))
    monkeypatch.setattr(ingest, "get_vector_store", fake_store)
    monkeypatch.setattr(ingest, "collection_stats", lambda s: (store.gravados(), 8))
    monkeypatch.setattr(ingest, "write_collection_metadata", lambda s, d: gravado.append(d) or 1)

    assert ingest.ingest_pdf() == 0

    total = sum(len(c) for c in store.chamadas)
    assert 40 <= total <= 70
    assert criacao["pre_delete"] is False  # collection ainda não existe: nada a apagar
    assert criacao["metadata"]["status"] == "incomplete"
    assert len(gravado) == 1
    final = gravado[0]
    assert final["status"] == "complete"
    assert final["chunk_count"] == total
    assert final["embedding_dim"] == 8
    assert final["fingerprint"] == criacao["metadata"]["fingerprint"]
    saida = capsys.readouterr().out
    assert "documentos_text_embedding_3_small" in saida
    assert str(total) in saida


def test_collection_existente_e_recriada(monkeypatch, settings):
    criacao = {}

    def fake_store(s, embeddings, *, pre_delete=False, collection_metadata=None):
        criacao["pre_delete"] = pre_delete
        criacao["store"] = FakeStore()
        return criacao["store"]

    monkeypatch.setattr(ingest, "load_settings", lambda **_: settings)
    monkeypatch.setattr(
        ingest, "read_collection_metadata", lambda s: {"status": "incomplete", "fingerprint": "x"}
    )
    monkeypatch.setattr(ingest, "get_embeddings", lambda s: DeterministicFakeEmbedding(size=8))
    monkeypatch.setattr(ingest, "get_vector_store", fake_store)
    monkeypatch.setattr(ingest, "collection_stats", lambda s: (criacao["store"].gravados(), 8))
    monkeypatch.setattr(ingest, "write_collection_metadata", lambda s, d: 1)

    assert ingest.ingest_pdf() == 0
    assert criacao["pre_delete"] is True


def _fluxo_com_banco(monkeypatch, settings, *, stats, rowcount, gravado):
    store = FakeStore()
    monkeypatch.setattr(ingest, "load_settings", lambda **_: settings)
    monkeypatch.setattr(ingest, "read_collection_metadata", lambda s: None)
    monkeypatch.setattr(ingest, "get_embeddings", lambda s: DeterministicFakeEmbedding(size=8))
    monkeypatch.setattr(ingest, "get_vector_store", lambda *a, **k: store)
    monkeypatch.setattr(ingest, "collection_stats", lambda s: stats(store))
    monkeypatch.setattr(
        ingest, "write_collection_metadata", lambda s, d: gravado.append(d) or rowcount
    )


def test_contagem_no_banco_diferente_falha_e_nao_marca_complete(monkeypatch, settings, capsys):
    """Se os vetores não ficaram na collection (ex.: IDs de outra collection), não é complete."""
    gravado = []
    _fluxo_com_banco(monkeypatch, settings, stats=lambda st: (0, None), rowcount=1, gravado=gravado)

    assert ingest.ingest_pdf() == 1
    assert gravado == []
    erro = capsys.readouterr().err
    assert "0 vetores" in erro and "incomplete" in erro


def test_cmetadata_nao_atualizado_falha(monkeypatch, settings, capsys):
    gravado = []
    _fluxo_com_banco(
        monkeypatch, settings, stats=lambda st: (st.gravados(), 8), rowcount=0, gravado=gravado
    )

    assert ingest.ingest_pdf() == 1
    assert len(gravado) == 1  # tentou gravar o complete, mas o UPDATE não alterou nada
    assert "Ingestão concluída" not in capsys.readouterr().out


def test_config_invalida_sai_com_codigo_1(monkeypatch, capsys):
    from config import ConfigError

    def falha(**_):
        raise ConfigError(["OPENAI_API_KEY vazia (LLM_PROVIDER=openai)."])

    monkeypatch.setattr(ingest, "load_settings", falha)
    assert ingest.ingest_pdf() == 1
    assert "OPENAI_API_KEY" in capsys.readouterr().err


def test_banco_fora_do_ar_sai_com_codigo_1(monkeypatch, settings, capsys):
    def sem_banco(s):
        raise ConnectionError("connection refused")

    monkeypatch.setattr(ingest, "load_settings", lambda **_: settings)
    monkeypatch.setattr(ingest, "read_collection_metadata", sem_banco)
    assert ingest.ingest_pdf() == 1
    assert "docker compose up -d" in capsys.readouterr().err


def test_falha_na_api_deixa_status_incompleto(monkeypatch, settings, capsys):
    gravado = []
    monkeypatch.setattr(ingest, "load_settings", lambda **_: settings)
    monkeypatch.setattr(ingest, "read_collection_metadata", lambda s: None)
    monkeypatch.setattr(ingest, "get_embeddings", lambda s: DeterministicFakeEmbedding(size=8))
    monkeypatch.setattr(
        ingest, "get_vector_store", lambda *a, **k: FakeStore(falhas=[HttpError(401)])
    )
    monkeypatch.setattr(ingest, "write_collection_metadata", lambda s, d: gravado.append(d) or 1)

    assert ingest.ingest_pdf() == 1
    assert gravado == []
    assert "incomplete" in capsys.readouterr().err


def test_pdf_ilegivel_sai_com_codigo_1_sem_traceback(monkeypatch, tmp_path, capsys):
    falso = tmp_path / "quebrado.pdf"
    falso.write_bytes(b"isto nao e um pdf")
    s = load_settings(env={"OPENAI_API_KEY": "sk-fake", "PDF_PATH": str(falso)})
    monkeypatch.setattr(ingest, "load_settings", lambda **_: s)
    monkeypatch.setattr(ingest, "read_collection_metadata", lambda s: None)

    assert ingest.ingest_pdf() == 1
    erro = capsys.readouterr().err
    assert "Não foi possível ler o PDF" in erro and "quebrado.pdf" in erro


def test_main_usa_saida_tolerante(monkeypatch):
    chamadas = []
    monkeypatch.setattr(ingest, "saida_tolerante", lambda: chamadas.append("ok"))
    monkeypatch.setattr(ingest, "ingest_pdf", lambda force=False: 0)
    assert ingest.main([]) == 0
    assert chamadas == ["ok"]
