"""Testes do módulo de configuração, sem rede e sem banco."""

from pathlib import Path

import pytest

import config
from config import (
    ConfigError,
    accepts_temperature,
    chat_model_kwargs,
    collection_name,
    get_chat_model,
    get_embeddings,
    load_settings,
)

ROOT_DIR = Path(__file__).resolve().parent.parent


def settings_for(**env):
    """Settings a partir de um ambiente explícito, sem ler o .env."""
    return load_settings(env=env)


# --- LLM_PROVIDER ----------------------------------------------------------


def test_auto_usa_openai_quando_so_a_chave_openai_existe():
    assert settings_for(OPENAI_API_KEY="sk-x").provider == "openai"


def test_auto_usa_gemini_quando_so_a_chave_google_existe():
    assert settings_for(GOOGLE_API_KEY="g-x").provider == "gemini"


def test_auto_prefere_openai_quando_as_duas_chaves_existem():
    assert settings_for(OPENAI_API_KEY="sk-x", GOOGLE_API_KEY="g-x").provider == "openai"


def test_provider_vazio_equivale_a_auto():
    assert settings_for(LLM_PROVIDER="", GOOGLE_API_KEY="g-x").provider == "gemini"


def test_provider_explicito_gemini_ignora_a_chave_openai():
    s = settings_for(LLM_PROVIDER="gemini", OPENAI_API_KEY="sk-x", GOOGLE_API_KEY="g-x")
    assert s.provider == "gemini"
    assert s.api_key == "g-x"


def test_provider_aceita_maiusculas_e_espacos():
    assert settings_for(LLM_PROVIDER=" OpenAI ", OPENAI_API_KEY="sk-x").provider == "openai"


def test_auto_sem_nenhuma_chave_cita_as_duas_variaveis():
    with pytest.raises(ConfigError) as exc:
        settings_for()
    assert "OPENAI_API_KEY" in str(exc.value)
    assert "GOOGLE_API_KEY" in str(exc.value)


def test_provider_explicito_sem_a_chave_dele_cita_a_variavel():
    with pytest.raises(ConfigError) as exc:
        settings_for(LLM_PROVIDER="gemini", OPENAI_API_KEY="sk-x")
    assert "GOOGLE_API_KEY" in str(exc.value)


def test_provider_invalido_gera_erro():
    with pytest.raises(ConfigError) as exc:
        settings_for(LLM_PROVIDER="anthropic", OPENAI_API_KEY="sk-x")
    assert "LLM_PROVIDER" in str(exc.value)


# --- ConfigError lista tudo -------------------------------------------------


def test_config_error_lista_todos_os_problemas_de_uma_vez():
    with pytest.raises(ConfigError) as exc:
        settings_for(
            LLM_PROVIDER="openai",
            LLM_TEMPERATURE="quente",
            OPENAI_REASONING_EFFORT="turbo",
        )
    assert len(exc.value.problems) == 3
    mensagem = str(exc.value)
    for variavel in ("OPENAI_API_KEY", "LLM_TEMPERATURE", "OPENAI_REASONING_EFFORT"):
        assert variavel in mensagem


def test_pdf_inexistente_so_e_erro_quando_exigido(tmp_path):
    ausente = tmp_path / "nao-existe.pdf"
    settings_for(OPENAI_API_KEY="sk-x", PDF_PATH=str(ausente))  # não exige: ok
    with pytest.raises(ConfigError) as exc:
        load_settings(env={"OPENAI_API_KEY": "sk-x", "PDF_PATH": str(ausente)}, require_pdf=True)
    assert "PDF_PATH" in str(exc.value)


# --- padrões ----------------------------------------------------------------


def test_padroes_openai():
    s = settings_for(OPENAI_API_KEY="sk-x")
    assert s.embedding_model == "text-embedding-3-small"
    assert s.chat_model == "gpt-6-luna"
    assert s.temperature == 0.0
    assert s.reasoning_effort == "low"
    assert s.database_url == "postgresql+psycopg://postgres:postgres@localhost:5432/rag"
    assert s.collection_base == "documentos"
    assert s.debug is False


def test_padroes_gemini():
    s = settings_for(GOOGLE_API_KEY="g-x")
    assert s.embedding_model == "models/gemini-embedding-001"
    assert s.chat_model == "gemini-3.5-flash-lite"


def test_variaveis_vazias_usam_o_padrao():
    s = settings_for(
        OPENAI_API_KEY="sk-x",
        OPENAI_EMBEDDING_MODEL="",
        DATABASE_URL="",
        PG_VECTOR_COLLECTION_NAME="",
        LLM_TEMPERATURE="",
    )
    assert s.embedding_model == "text-embedding-3-small"
    assert s.database_url.startswith("postgresql+psycopg://")
    assert s.collection_base == "documentos"
    assert s.temperature == 0.0


def test_modelos_configuraveis_pelo_env():
    s = settings_for(
        OPENAI_API_KEY="sk-x",
        OPENAI_EMBEDDING_MODEL="text-embedding-3-large",
        OPENAI_CHAT_MODEL="gpt-4o-mini",
    )
    assert s.embedding_model == "text-embedding-3-large"
    assert s.chat_model == "gpt-4o-mini"


def test_pdf_path_padrao_e_o_document_pdf_da_raiz():
    assert settings_for(OPENAI_API_KEY="sk-x").pdf_path == ROOT_DIR / "document.pdf"


def test_pdf_path_relativo_e_resolvido_a_partir_da_raiz():
    s = settings_for(OPENAI_API_KEY="sk-x", PDF_PATH="dados/outro.pdf")
    assert s.pdf_path == ROOT_DIR / "dados" / "outro.pdf"


def test_pdf_path_absoluto_e_mantido(tmp_path):
    alvo = tmp_path / "x.pdf"
    assert settings_for(OPENAI_API_KEY="sk-x", PDF_PATH=str(alvo)).pdf_path == alvo


@pytest.mark.parametrize("valor", ["true", "1", "yes", "on", "sim", "TRUE"])
def test_debug_verdadeiro(valor):
    assert settings_for(OPENAI_API_KEY="sk-x", DEBUG=valor).debug is True


@pytest.mark.parametrize("valor", ["", "false", "0", "no"])
def test_debug_falso(valor):
    assert settings_for(OPENAI_API_KEY="sk-x", DEBUG=valor).debug is False


def test_chave_nao_aparece_no_repr():
    s = settings_for(OPENAI_API_KEY="sk-segredo-123")
    assert "sk-segredo-123" not in repr(s)


# --- nome da collection -----------------------------------------------------


def test_collection_name_openai():
    s = settings_for(OPENAI_API_KEY="sk-x")
    assert collection_name(s) == "documentos_text_embedding_3_small"


def test_collection_name_gemini_tira_o_prefixo_models():
    s = settings_for(GOOGLE_API_KEY="g-x")
    assert collection_name(s) == "documentos_gemini_embedding_001"


def test_collection_name_usa_o_nome_base_do_env():
    s = settings_for(OPENAI_API_KEY="sk-x", PG_VECTOR_COLLECTION_NAME="meu_pdf")
    assert collection_name(s) == "meu_pdf_text_embedding_3_small"


# --- temperature e raciocínio ----------------------------------------------


@pytest.mark.parametrize(
    "provider, model, esperado",
    [
        ("openai", "gpt-4o-mini", True),
        ("openai", "gpt-4.1-mini", True),
        ("openai", "gpt-5-nano", False),
        ("openai", "gpt-6-luna", False),
        ("openai", "gpt-5.6-luna", False),
        ("openai", "o3-mini", False),
        ("gemini", "gemini-2.5-flash-lite", True),
        ("gemini", "gemini-3.1-flash-lite", True),
        ("gemini", "gemini-3.5-flash-lite", False),
        ("gemini", "gemini-3.6-flash", False),
        ("gemini", "gemini-4-hydrogen", False),
    ],
)
def test_accepts_temperature(provider, model, esperado):
    assert accepts_temperature(provider, model) is esperado


def test_kwargs_do_gpt_6_luna_omitem_temperature_e_levam_reasoning_effort():
    kwargs = chat_model_kwargs(settings_for(OPENAI_API_KEY="sk-x"))
    assert "temperature" not in kwargs
    assert kwargs["reasoning_effort"] == "low"
    assert kwargs["model"] == "gpt-6-luna"


def test_kwargs_de_modelo_openai_classico_levam_temperature_e_nao_reasoning():
    kwargs = chat_model_kwargs(
        settings_for(OPENAI_API_KEY="sk-x", OPENAI_CHAT_MODEL="gpt-4o-mini", LLM_TEMPERATURE="0.2")
    )
    assert kwargs["temperature"] == 0.2
    assert "reasoning_effort" not in kwargs


def test_kwargs_do_gemini_3_5_omitem_temperature():
    kwargs = chat_model_kwargs(settings_for(GOOGLE_API_KEY="g-x"))
    assert "temperature" not in kwargs
    assert "reasoning_effort" not in kwargs


def test_kwargs_do_gemini_2_5_levam_temperature():
    kwargs = chat_model_kwargs(
        settings_for(GOOGLE_API_KEY="g-x", GOOGLE_CHAT_MODEL="gemini-2.5-flash-lite")
    )
    assert kwargs["temperature"] == 0.0


def test_reasoning_effort_configuravel():
    s = settings_for(OPENAI_API_KEY="sk-x", OPENAI_REASONING_EFFORT="none")
    assert chat_model_kwargs(s)["reasoning_effort"] == "none"


# --- factories (sem rede: só constroem os objetos) -------------------------


def test_factories_openai():
    s = settings_for(OPENAI_API_KEY="sk-x")
    from langchain_openai import ChatOpenAI, OpenAIEmbeddings

    emb = get_embeddings(s)
    llm = get_chat_model(s)
    assert isinstance(emb, OpenAIEmbeddings) and emb.model == "text-embedding-3-small"
    assert isinstance(llm, ChatOpenAI) and llm.model_name == "gpt-6-luna"
    assert llm.temperature is None


def test_factories_gemini():
    s = settings_for(GOOGLE_API_KEY="g-x")
    from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings

    emb = get_embeddings(s)
    llm = get_chat_model(s)
    assert isinstance(emb, GoogleGenerativeAIEmbeddings)
    assert emb.model == "models/gemini-embedding-001"
    assert isinstance(llm, ChatGoogleGenerativeAI)


def test_embeddings_gemini_nao_abre_canal_grpc_asyncio():
    """O canal grpc_asyncio criado no construtor imprime um traceback do grpcio
    quando é destruído no encerramento do Python. Com REST, nenhum é criado."""
    emb = get_embeddings(settings_for(GOOGLE_API_KEY="g-x"))
    assert "GrpcAsyncIO" not in type(emb.async_client.transport).__name__
    assert "Grpc" not in type(emb.client.transport).__name__


# --- leitura do .env --------------------------------------------------------


def test_sem_env_explicito_le_o_dotenv_e_o_ambiente(monkeypatch):
    chamadas = []
    monkeypatch.setattr(config, "load_dotenv", lambda *a, **k: chamadas.append(1))
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GOOGLE_API_KEY", "g-do-ambiente")
    s = load_settings()
    assert chamadas == [1]
    assert s.provider == "gemini"
    assert s.api_key == "g-do-ambiente"


# --- utilitários de saída ---------------------------------------------------


def test_short_error_fica_na_primeira_linha():
    from config import short_error

    erro = RuntimeError("429 quota excedida\nviolations {\n  quota_metric: x\n}")
    assert short_error(erro) == "RuntimeError: 429 quota excedida"
    assert short_error(ValueError()) == "ValueError"


def test_saida_tolerante_reconfigura_stdout_e_stderr(monkeypatch):
    import sys

    from config import saida_tolerante

    chamadas = []

    class Stream:
        def __init__(self, nome):
            self.nome = nome

        def reconfigure(self, **kwargs):
            chamadas.append((self.nome, kwargs))

    monkeypatch.setattr(sys, "stdout", Stream("out"))
    monkeypatch.setattr(sys, "stderr", Stream("err"))
    saida_tolerante()
    assert chamadas == [("out", {"errors": "replace"}), ("err", {"errors": "replace"})]
