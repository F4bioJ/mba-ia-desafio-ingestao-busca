"""Testes da busca, sem rede e sem banco (store e LLM falsos)."""

import hashlib

import pytest
from langchain_core.documents import Document
from langchain_core.runnables import RunnableLambda

import search
from config import ConfigError, load_settings
from search import (
    PROMPT_TEMPLATE,
    build_chain,
    format_results,
    normalizar_resposta,
    search_prompt,
)

# sha256 do PROMPT_TEMPLATE do repositório base (devfullcycle, src/search.py).
PROMPT_SHA256 = "fe7097c2faa76f5dbe8439efa21cce5b711b7659505061d2ce3fbf4a1315eb73"
FRASE_PADRAO = "Não tenho informações necessárias para responder sua pergunta."


class FakeStore:
    def __init__(self, resultados):
        self.resultados = resultados
        self.chamadas = []

    def similarity_search_with_score(self, query, k=4):
        self.chamadas.append((query, k))
        return self.resultados[:k]


def resultados_fake(n=12):
    return [
        (
            Document(
                page_content=f"Empresa {i} Ltda R$ {i}.000,00 {2000 + i}",
                metadata={"page": i // 2, "chunk_index": i},
            ),
            0.1 + i / 100,
        )
        for i in range(n)
    ]


class LLMQueCaptura:
    """Faz o papel do LLM: guarda o prompt recebido e devolve uma resposta fixa."""

    def __init__(self, resposta="  resposta do modelo \n"):
        self.prompts = []
        self.resposta = resposta
        self.runnable = RunnableLambda(self._invoke)

    def _invoke(self, prompt_value):
        self.prompts.append(prompt_value.to_string())
        return self.resposta


# --- PROMPT_TEMPLATE --------------------------------------------------------


def test_prompt_template_identico_ao_do_repositorio_base():
    assert hashlib.sha256(PROMPT_TEMPLATE.encode("utf-8")).hexdigest() == PROMPT_SHA256


def test_prompt_template_tem_as_duas_variaveis():
    assert "{contexto}" in PROMPT_TEMPLATE
    assert "{pergunta}" in PROMPT_TEMPLATE
    assert FRASE_PADRAO in PROMPT_TEMPLATE


# --- build_chain ------------------------------------------------------------


def test_chain_busca_com_k_10():
    store = FakeStore(resultados_fake())
    llm = LLMQueCaptura()
    build_chain(store, llm.runnable).invoke("Qual o faturamento?")
    assert store.chamadas == [("Qual o faturamento?", 10)]


def test_chain_aceita_outro_k():
    store = FakeStore(resultados_fake())
    build_chain(store, LLMQueCaptura().runnable, k=3).invoke("x")
    assert store.chamadas[0][1] == 3


def test_prompt_final_tem_trechos_separados_por_linha_em_branco_e_a_pergunta():
    resultados = resultados_fake(10)
    store = FakeStore(resultados)
    llm = LLMQueCaptura()
    build_chain(store, llm.runnable).invoke("Qual o faturamento da Empresa 3?")

    contexto = "\n\n".join(doc.page_content for doc, _ in resultados)
    esperado = PROMPT_TEMPLATE.format(contexto=contexto, pergunta="Qual o faturamento da Empresa 3?")
    assert llm.prompts == [esperado]


def test_contexto_leva_so_o_texto_sem_metadados_nem_score():
    store = FakeStore(resultados_fake(2))
    llm = LLMQueCaptura()
    build_chain(store, llm.runnable).invoke("x")
    prompt = llm.prompts[0]
    assert "chunk_index" not in prompt
    assert "0.1" not in prompt


def test_chain_devolve_texto_do_llm():
    store = FakeStore(resultados_fake())
    resposta = build_chain(store, LLMQueCaptura("10 milhões").runnable).invoke("x")
    assert resposta == "10 milhões"


@pytest.mark.parametrize(
    "bruta",
    [
        FRASE_PADRAO,
        f'"{FRASE_PADRAO}"',
        f"  “{FRASE_PADRAO}”\n",
        f"'{FRASE_PADRAO}'",
    ],
)
def test_chain_entrega_a_frase_padrao_sem_aspas(bruta):
    """O prompt mostra a frase entre aspas e o modelo às vezes as repete."""
    store = FakeStore(resultados_fake())
    assert build_chain(store, LLMQueCaptura(bruta).runnable).invoke("x") == FRASE_PADRAO


@pytest.mark.parametrize(
    "texto",
    ['"R$ 10.000.000,00"', 'A empresa se chama "Alfa".', f'"{FRASE_PADRAO}" Paris.'],
)
def test_normalizar_resposta_nao_mexe_em_outras_respostas(texto):
    assert normalizar_resposta(texto) == texto


def test_gancho_do_debug_recebe_os_pares_com_score():
    resultados = resultados_fake()
    store = FakeStore(resultados)
    recebidos = []
    build_chain(store, LLMQueCaptura().runnable, on_results=recebidos.append).invoke("x")
    assert recebidos == [resultados[:10]]
    assert all(isinstance(score, float) for _, score in recebidos[0])


def test_sem_gancho_nao_falha():
    store = FakeStore(resultados_fake())
    build_chain(store, LLMQueCaptura().runnable, on_results=None).invoke("x")


# --- saída do debug ---------------------------------------------------------


def test_format_results_mostra_rank_score_pagina_e_inicio_do_trecho():
    doc = Document(
        page_content="Nome da empresa Faturamento Ano de fundação\nSuperTechIABrazil R$ 10.000.000,00 2025\n"
        + "x" * 300,
        metadata={"page": 0},
    )
    saida = format_results([(doc, 0.123456)])
    assert "#1" in saida
    assert "0.1235" in saida
    assert "pág. 1" in saida
    assert "SuperTechIABrazil" in saida
    assert "x" * 300 not in saida  # trecho resumido


def test_format_results_usa_page_label_quando_existe():
    doc = Document(page_content="abc", metadata={"page": 4, "page_label": "5"})
    assert "pág. 5" in format_results([(doc, 0.5)])


def test_format_results_sem_pagina():
    doc = Document(page_content="abc", metadata={})
    assert "pág. ?" in format_results([(doc, 0.5)])


def test_format_results_numera_todos():
    saida = format_results(resultados_fake(10))
    assert "#10" in saida
    assert "#11" not in saida


# --- search_prompt ----------------------------------------------------------

ENV_OPENAI = {"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "sk-teste"}


@pytest.fixture
def fakes(monkeypatch):
    """Troca settings, banco, embeddings, store e LLM por fakes. Devolve o estado."""
    estado = {
        "settings": load_settings(ENV_OPENAI),
        "metadata": {"status": "complete", "chunk_count": 67},
        "store": FakeStore(resultados_fake()),
        "llm": LLMQueCaptura("  10 milhões de reais.  \n"),
    }

    def fake_load_settings(*args, **kwargs):
        if isinstance(estado["settings"], Exception):
            raise estado["settings"]
        return estado["settings"]

    def fake_read_metadata(settings):
        if isinstance(estado["metadata"], Exception):
            raise estado["metadata"]
        return estado["metadata"]

    monkeypatch.setattr(search, "load_settings", fake_load_settings)
    monkeypatch.setattr(search, "read_collection_metadata", fake_read_metadata)
    monkeypatch.setattr(search, "get_embeddings", lambda settings: object())
    monkeypatch.setattr(search, "get_vector_store", lambda settings, emb: estado["store"])
    monkeypatch.setattr(search, "get_chat_model", lambda settings: estado["llm"].runnable)
    return estado


def test_search_prompt_com_pergunta_devolve_resposta_sem_espacos(fakes):
    assert search_prompt("Qual o faturamento?") == "10 milhões de reais."


def test_search_prompt_sem_pergunta_devolve_chain(fakes):
    chain = search_prompt()
    assert chain is not None
    assert chain.invoke("x").strip() == "10 milhões de reais."


def test_search_prompt_erro_do_banco_mostra_so_a_primeira_linha(fakes, capsys):
    fakes["metadata"] = RuntimeError("429 quota excedida\nviolations {\n  quota_metric: x\n}")
    assert search_prompt() is None
    erro = capsys.readouterr().err
    assert "429 quota excedida" in erro
    assert "quota_metric" not in erro


def test_search_prompt_sem_collection_devolve_none(fakes, capsys):
    fakes["metadata"] = None
    assert search_prompt() is None
    saida = capsys.readouterr()
    assert "python src/ingest.py" in saida.out + saida.err
    assert "text-embedding-3-small" in saida.out + saida.err


def test_search_prompt_collection_incompleta_devolve_none(fakes, capsys):
    fakes["metadata"] = {"status": "incomplete"}
    assert search_prompt() is None
    assert "python src/ingest.py" in "".join(capsys.readouterr())


def test_search_prompt_config_invalida_devolve_none(fakes, capsys):
    fakes["settings"] = ConfigError(["OPENAI_API_KEY vazia"])
    assert search_prompt() is None
    assert "OPENAI_API_KEY vazia" in "".join(capsys.readouterr())


def test_search_prompt_banco_fora_do_ar_devolve_none(fakes, capsys):
    fakes["metadata"] = ConnectionError("connection refused")
    assert search_prompt() is None
    assert "docker compose up -d" in "".join(capsys.readouterr())


def test_search_prompt_erro_ao_montar_o_llm_devolve_none(fakes, monkeypatch, capsys):
    def explode(settings):
        raise ValueError("chave inválida")

    monkeypatch.setattr(search, "get_chat_model", explode)
    assert search_prompt() is None
    assert "chave inválida" in "".join(capsys.readouterr())


def test_search_prompt_debug_imprime_os_trechos(fakes, capsys):
    search_prompt("x", debug=True)
    saida = capsys.readouterr().out
    assert "#1" in saida and "#10" in saida
    assert "score" in saida.lower()


def test_search_prompt_sem_debug_nao_imprime_trechos(fakes, capsys):
    search_prompt("x", debug=False)
    assert "#1" not in capsys.readouterr().out


def test_search_prompt_debug_padrao_vem_das_settings(fakes, capsys):
    fakes["settings"] = load_settings({**ENV_OPENAI, "DEBUG": "true"})
    search_prompt("x")
    assert "#10" in capsys.readouterr().out
