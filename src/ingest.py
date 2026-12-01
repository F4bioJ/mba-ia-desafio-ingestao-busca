"""Ingestão do PDF no PostgreSQL + pgVector.

Uso: python src/ingest.py [--force]

Lê o PDF, divide em chunks de 1000 caracteres com overlap de 150, gera os
embeddings do provedor configurado e grava na collection do modelo. Pula a
ingestão quando o PDF e a configuração não mudaram (ver docs/adr/0004).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional, Sequence

from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from tenacity import Retrying, retry_if_exception, stop_after_attempt

from config import (
    ConfigError,
    collection_name,
    collection_stats,
    get_embeddings,
    get_vector_store,
    load_settings,
    read_collection_metadata,
    saida_tolerante,
    short_error,
    write_collection_metadata,
)

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
SPLITTER_ID = "recursive-v1"
BATCH_SIZE = 20
MAX_ATTEMPTS = 5
MAX_BACKOFF = 30  # segundos, sem dica do servidor
MAX_HINT_WAIT = 90  # segundos, teto para a dica do servidor
_RETRY_HINT = re.compile(r"retry in ([\d.]+)\s*s", re.IGNORECASE)

_TRANSIENT_NAMES = {
    "APITimeoutError",
    "APIConnectionError",
    "RateLimitError",
    "ResourceExhausted",
    "ServiceUnavailable",
    "DeadlineExceeded",
}


# --- etapas puras -----------------------------------------------------------


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 16), b""):
            digest.update(bloco)
    return digest.hexdigest()


def compute_fingerprint(
    pdf_sha256: str,
    provider: str,
    embedding_model: str,
    collection: str,
    chunk_size: int = CHUNK_SIZE,
    chunk_overlap: int = CHUNK_OVERLAP,
) -> str:
    """Identifica o conteúdo da collection: PDF, modelo, collection e parâmetros do chunking.

    A collection entra porque os IDs dos chunks derivam do fingerprint e o id do
    langchain_pg_embedding é chave primária global: sem ela, a mesma ingestão em
    outra collection sobrescreveria as linhas da primeira (upsert por id).
    """
    payload = {
        "pdf_sha256": pdf_sha256,
        "provider": provider,
        "embedding_model": embedding_model,
        "collection": collection,
        "chunk_size": chunk_size,
        "chunk_overlap": chunk_overlap,
        "splitter": SPLITTER_ID,
    }
    canonico = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def should_skip(metadata: Optional[dict], fingerprint: str, force: bool) -> bool:
    if force or not metadata:
        return False
    return metadata.get("status") == "complete" and metadata.get("fingerprint") == fingerprint


def make_splitter() -> RecursiveCharacterTextSplitter:
    return RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)


def _is_empty(value) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple, dict, set)):
        return len(value) == 0
    return False


def enrich_chunks(
    chunks: Sequence[Document],
    *,
    source: str,
    provider: str,
    embedding_model: str,
    pdf_sha256: str,
    ingested_at: str,
) -> list[Document]:
    """Novos Documents com metadados limpos e enriquecidos (ver docs/adr/0005)."""
    enriquecidos = []
    for i, chunk in enumerate(chunks):
        meta = {k: v for k, v in chunk.metadata.items() if not _is_empty(v)}
        meta.update(
            source=source,
            chunk_index=i,
            embedding_provider=provider,
            embedding_model=embedding_model,
            ingested_at=ingested_at,
            pdf_sha256=pdf_sha256,
        )
        enriquecidos.append(Document(page_content=chunk.page_content, metadata=meta))
    return enriquecidos


def chunk_ids(fingerprint: str, n: int) -> list[str]:
    return [f"{fingerprint[:8]}-{i:04d}" for i in range(n)]


def batched(items: Sequence, size: int) -> list[list]:
    return [list(items[i : i + size]) for i in range(0, len(items), size)]


def is_transient(exc: BaseException) -> bool:
    """Rate limit, timeout, falha de conexão ou 5xx, olhando também as causas."""
    for erro in _chain(exc):
        if isinstance(erro, (TimeoutError, ConnectionError)):
            return True
        if type(erro).__name__ in _TRANSIENT_NAMES:
            return True
        for attr in ("status_code", "code"):
            status = getattr(erro, attr, None)
            if isinstance(status, int) and (status in (408, 429) or status >= 500):
                return True
    return False


def _chain(exc: Optional[BaseException]):
    vistos = set()
    while exc is not None and id(exc) not in vistos:
        vistos.add(id(exc))
        yield exc
        exc = exc.__cause__ or exc.__context__


def retry_after(exc: BaseException) -> Optional[float]:
    """Segundos de espera sugeridos pelo servidor ("Please retry in 44.5s"), se houver."""
    for erro in _chain(exc):
        match = _RETRY_HINT.search(str(erro))
        if match:
            return float(match.group(1))
    return None


def wait_seconds(exc: BaseException, attempt: int) -> float:
    """Espera antes da próxima tentativa: a dica do servidor + 1 s, ou backoff exponencial."""
    dica = retry_after(exc)
    if dica is not None:
        return min(dica + 1, MAX_HINT_WAIT)
    return min(2 ** attempt, MAX_BACKOFF)


def _wait_from_state(retry_state) -> float:
    return wait_seconds(retry_state.outcome.exception(), retry_state.attempt_number)


def _avisa_espera(retry_state) -> None:
    print(
        f"  erro transitório ({short_error(retry_state.outcome.exception())}); "
        f"tentativa {retry_state.attempt_number + 1}/{MAX_ATTEMPTS} em "
        f"{retry_state.next_action.sleep:.0f} s"
    )


def add_in_batches(
    store,
    documents: Sequence[Document],
    ids: Sequence[str],
    *,
    batch_size: int = BATCH_SIZE,
    on_batch: Optional[Callable[[int, int], None]] = None,
    wait=None,
) -> None:
    """add_documents em lotes, repetindo só os erros transitórios (ver docs/adr/0010)."""
    lotes = list(zip(batched(documents, batch_size), batched(ids, batch_size)))
    for numero, (docs_lote, ids_lote) in enumerate(lotes, start=1):
        for tentativa in Retrying(
            stop=stop_after_attempt(MAX_ATTEMPTS),
            wait=wait if wait is not None else _wait_from_state,
            retry=retry_if_exception(is_transient),
            before_sleep=_avisa_espera,
            reraise=True,
        ):
            with tentativa:
                store.add_documents(docs_lote, ids=ids_lote)
        if on_batch:
            on_batch(numero, len(lotes))


# --- fluxo ------------------------------------------------------------------


def _erro(mensagem: str) -> int:
    print(mensagem, file=sys.stderr)
    return 1


def ingest_pdf(force: bool = False) -> int:
    """Executa a ingestão. Devolve o código de saída (0 ok ou nada a fazer, 1 erro)."""
    inicio = time.monotonic()
    try:
        settings = load_settings(require_pdf=True)
    except ConfigError as exc:
        return _erro(str(exc))

    nome = collection_name(settings)
    try:
        pdf_sha = file_sha256(settings.pdf_path)
    except OSError as exc:
        return _erro(f"Não foi possível ler o PDF {settings.pdf_path} ({short_error(exc)}).")
    fingerprint = compute_fingerprint(pdf_sha, settings.provider, settings.embedding_model, nome)

    try:
        atual = read_collection_metadata(settings)
    except Exception as exc:
        return _erro(
            f"Não foi possível acessar o banco ({short_error(exc)}).\n"
            "Confira se o Postgres está no ar (docker compose up -d) e a DATABASE_URL."
        )

    if should_skip(atual, fingerprint, force):
        print(
            f"Nada a fazer: PDF e configuração inalterados "
            f"(collection {nome}, {atual.get('chunk_count', '?')} chunks). "
            "Use --force para refazer."
        )
        return 0

    try:
        paginas = PyPDFLoader(str(settings.pdf_path)).load()
    except Exception as exc:
        return _erro(f"Não foi possível ler o PDF {settings.pdf_path} ({short_error(exc)}).")
    chunks = make_splitter().split_documents(paginas)
    if not chunks:
        return _erro(f"Nenhum texto extraído de {settings.pdf_path}.")

    ingested_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    documentos = enrich_chunks(
        chunks,
        source=settings.pdf_path.name,
        provider=settings.provider,
        embedding_model=settings.embedding_model,
        pdf_sha256=pdf_sha,
        ingested_at=ingested_at,
    )
    metadata = {
        "fingerprint": fingerprint,
        "status": "incomplete",
        "source": settings.pdf_path.name,
        "pdf_sha256": pdf_sha,
        "embedding_provider": settings.provider,
        "embedding_model": settings.embedding_model,
        "chunk_size": CHUNK_SIZE,
        "chunk_overlap": CHUNK_OVERLAP,
        "splitter": SPLITTER_ID,
    }

    print(
        f"Ingerindo {settings.pdf_path.name}: {len(paginas)} páginas, {len(documentos)} chunks, "
        f"{settings.provider} / {settings.embedding_model} -> collection {nome}"
    )
    try:
        embeddings = get_embeddings(settings)
        # Recria só a collection deste modelo; as dos outros modelos ficam intactas.
        store = get_vector_store(
            settings, embeddings, pre_delete=atual is not None, collection_metadata=metadata
        )
        add_in_batches(
            store,
            documentos,
            chunk_ids(fingerprint, len(documentos)),
            on_batch=lambda i, total: print(f"  lote {i}/{total} gravado"),
        )
        # Confere no banco o que ficou gravado (e lê a dimensão sem chamar a API de novo).
        gravados, dimensao = collection_stats(settings)
        if gravados != len(documentos):
            return _erro(
                f"A collection {nome} ficou com {gravados} vetores, esperado {len(documentos)}.\n"
                f"Ela continua com status incomplete; rode `python src/ingest.py --force`."
            )
        alteradas = write_collection_metadata(
            settings,
            {
                **metadata,
                "status": "complete",
                "chunk_count": len(documentos),
                "embedding_dim": dimensao,
                "pages": len(paginas),
                "ingested_at": ingested_at,
            },
        )
        if alteradas != 1:
            return _erro(
                f"Não foi possível marcar a collection {nome} como complete "
                f"({alteradas} linhas alteradas). Rode `python src/ingest.py` de novo."
            )
    except Exception as exc:
        return _erro(
            f"Falha na ingestão ({short_error(exc)}).\n"
            f"A collection {nome} ficou com status incomplete; rode de novo para refazer."
        )

    print(
        "Ingestão concluída\n"
        f"  arquivo:    {settings.pdf_path.name}\n"
        f"  páginas:    {len(paginas)}\n"
        f"  chunks:     {len(documentos)} (tamanho {CHUNK_SIZE}, overlap {CHUNK_OVERLAP})\n"
        f"  provedor:   {settings.provider} / {settings.embedding_model}\n"
        f"  dimensão:   {dimensao}\n"
        f"  collection: {nome}\n"
        f"  tempo:      {time.monotonic() - inicio:.1f} s"
    )
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    saida_tolerante()
    parser = argparse.ArgumentParser(description="Ingere o PDF no PostgreSQL + pgVector.")
    parser.add_argument(
        "--force", action="store_true", help="refaz a ingestão mesmo sem mudanças no PDF"
    )
    args = parser.parse_args(argv)
    return ingest_pdf(force=args.force)


if __name__ == "__main__":
    sys.exit(main())
