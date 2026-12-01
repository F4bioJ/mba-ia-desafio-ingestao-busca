"""Testes do chat no terminal, sem rede e sem banco (chain e entradas falsas)."""

import os

import pytest

import chat
from chat import run_chat


class FakeChain:
    def __init__(self, respostas=None, erro_em=None):
        self.respostas = respostas or {}
        self.erro_em = erro_em or {}
        self.perguntas = []

    def invoke(self, pergunta):
        self.perguntas.append(pergunta)
        if pergunta in self.erro_em:
            raise self.erro_em[pergunta]
        return self.respostas.get(pergunta, f"  resposta para {pergunta} \n")


def entradas(*itens):
    """input_fn falso: devolve cada item; exceções (classe ou instância) são lançadas."""
    fila = list(itens)
    prompts = []

    def _input(prompt=""):
        prompts.append(prompt)
        if not fila:
            raise EOFError
        item = fila.pop(0)
        if isinstance(item, BaseException) or (
            isinstance(item, type) and issubclass(item, BaseException)
        ):
            raise item
        return item

    _input.prompts = prompts
    return _input


class Saida:
    def __init__(self):
        self.linhas = []

    def __call__(self, *args, **kwargs):
        self.linhas.append(" ".join(str(a) for a in args))

    @property
    def texto(self):
        return "\n".join(self.linhas)


# --- run_chat ---------------------------------------------------------------


def test_pergunta_e_resposta_no_formato_do_enunciado():
    chain = FakeChain({"Qual o faturamento?": " O faturamento foi de 10 milhões de reais. \n"})
    entrada, saida = entradas("Qual o faturamento?", "sair"), Saida()

    run_chat(chain, input_fn=entrada, print_fn=saida)

    assert entrada.prompts[0] == "PERGUNTA: "
    assert chain.perguntas == ["Qual o faturamento?"]
    assert "RESPOSTA: O faturamento foi de 10 milhões de reais.\n" in saida.linhas


def test_pergunta_chega_sem_espacos_nas_pontas():
    chain = FakeChain()
    run_chat(chain, input_fn=entradas("   pergunta   ", "sair"), print_fn=Saida())
    assert chain.perguntas == ["pergunta"]


def test_mostra_instrucao_de_como_sair():
    saida = Saida()
    run_chat(FakeChain(), input_fn=entradas("sair"), print_fn=saida)
    assert "Faça sua pergunta (digite 'sair' para encerrar):" in saida.texto


def test_linha_vazia_e_ignorada():
    chain = FakeChain()
    entrada = entradas("", "   ", "pergunta", "sair")

    run_chat(chain, input_fn=entrada, print_fn=Saida())

    assert chain.perguntas == ["pergunta"]
    assert len(entrada.prompts) == 4


@pytest.mark.parametrize("comando", ["sair", "exit", "quit", "SAIR", "  Sair  ", "Exit"])
def test_comandos_de_saida_encerram(comando):
    chain = FakeChain()
    saida = Saida()

    run_chat(chain, input_fn=entradas(comando, "nunca lida"), print_fn=saida)

    assert chain.perguntas == []
    assert "Até logo." in saida.texto


@pytest.mark.parametrize("excecao", [EOFError, KeyboardInterrupt])
def test_eof_e_ctrl_c_na_leitura_encerram_sem_traceback(excecao):
    saida = Saida()
    run_chat(FakeChain(), input_fn=entradas("pergunta", excecao), print_fn=saida)
    assert "Até logo." in saida.texto


def test_ctrl_c_durante_a_resposta_encerra_sem_traceback():
    chain = FakeChain(erro_em={"pergunta": KeyboardInterrupt()})
    saida = Saida()

    run_chat(chain, input_fn=entradas("pergunta", "outra"), print_fn=saida)

    assert chain.perguntas == ["pergunta"]
    assert "Até logo." in saida.texto


def test_erro_na_chain_nao_derruba_o_loop():
    chain = FakeChain(erro_em={"falha": RuntimeError("rate limit")})
    saida = Saida()

    run_chat(chain, input_fn=entradas("falha", "ok", "sair"), print_fn=saida)

    assert chain.perguntas == ["falha", "ok"]
    assert "RESPOSTA: [erro ao consultar o modelo: RuntimeError: rate limit]\n" in saida.linhas
    assert "RESPOSTA: resposta para ok\n" in saida.linhas


def test_erro_de_varias_linhas_aparece_so_na_primeira():
    erro = RuntimeError("429 quota excedida\nviolations {\n  quota_metric: x\n}")
    chain = FakeChain(erro_em={"falha": erro})
    saida = Saida()

    run_chat(chain, input_fn=entradas("falha", "sair"), print_fn=saida)

    assert "RESPOSTA: [erro ao consultar o modelo: RuntimeError: 429 quota excedida]\n" in saida.linhas
    assert "quota_metric" not in saida.texto


def test_sem_memoria_cada_pergunta_vai_sozinha_para_a_chain():
    chain = FakeChain()
    run_chat(chain, input_fn=entradas("primeira", "segunda", "sair"), print_fn=Saida())
    assert chain.perguntas == ["primeira", "segunda"]


# --- main -------------------------------------------------------------------


@pytest.fixture
def sem_debug(monkeypatch):
    monkeypatch.delenv("DEBUG", raising=False)


def test_main_sem_chain_avisa_e_sai_com_erro(monkeypatch, capsys, sem_debug):
    monkeypatch.setattr(chat, "search_prompt", lambda **k: None)
    monkeypatch.setattr(chat, "run_chat", lambda *a, **k: pytest.fail("não deveria abrir o chat"))

    assert chat.main([]) == 1
    assert "Não foi possível iniciar o chat" in capsys.readouterr().out


def test_main_abre_o_chat_com_a_chain(monkeypatch, sem_debug):
    chain = FakeChain()
    recebido = {}
    monkeypatch.setattr(chat, "search_prompt", lambda **k: chain)
    monkeypatch.setattr(chat, "header", lambda **k: "cabeçalho")
    monkeypatch.setattr(chat, "run_chat", lambda c, **k: recebido.setdefault("chain", c))

    assert chat.main([]) == 0
    assert recebido["chain"] is chain


def _captura_main(monkeypatch, argv):
    """Roda chat.main com fakes e devolve o debug pedido à chain e ao cabeçalho."""
    visto = {}

    def fake_search_prompt(question=None, debug=None):
        visto["search_prompt"] = debug
        return FakeChain()

    def fake_header(debug=False):
        visto["header"] = debug
        return "cabeçalho"

    monkeypatch.setattr(chat, "search_prompt", fake_search_prompt)
    monkeypatch.setattr(chat, "header", fake_header)
    monkeypatch.setattr(chat, "run_chat", lambda *a, **k: None)
    assert chat.main(argv) == 0
    return visto


def test_main_debug_liga_o_debug_da_chain_e_do_cabecalho(monkeypatch, sem_debug):
    assert _captura_main(monkeypatch, ["--debug"]) == {"search_prompt": True, "header": True}


def test_main_sem_debug_deixa_a_decisao_para_o_env(monkeypatch, sem_debug):
    """None = search_prompt usa o DEBUG do .env."""
    assert _captura_main(monkeypatch, []) == {"search_prompt": None, "header": False}


def test_main_debug_nao_altera_o_ambiente(monkeypatch, sem_debug):
    _captura_main(monkeypatch, ["--debug"])
    assert "DEBUG" not in os.environ


def test_saida_redirecionada_em_cp1252_nao_quebra_com_caractere_fora_do_encoding():
    import subprocess

    codigo = (
        "import sys, io; "
        "sys.stdout = io.TextIOWrapper(io.BytesIO(), encoding='cp1252'); "
        "import config; config.saida_tolerante(); print('RESPOSTA: ≈ 10 milhões 🚀'); "
        "sys.stderr.write('ok')"
    )
    r = subprocess.run(
        [__import__("sys").executable, "-c", codigo],
        capture_output=True,
        cwd=os.path.join(os.path.dirname(__file__), "..", "src"),
    )
    assert r.returncode == 0, r.stderr.decode(errors="replace")
    assert r.stderr.endswith(b"ok")


# --- cabeçalho ----------------------------------------------------------------


def test_cabecalho_mostra_provedor_modelos_e_collection(monkeypatch):
    from config import load_settings

    settings = load_settings({"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "sk-teste"})
    monkeypatch.setattr(chat, "load_settings", lambda: settings)

    texto = chat.header()

    assert "openai" in texto
    assert "gpt-6-luna" in texto
    assert "text-embedding-3-small" in texto
    assert "documentos_text_embedding_3_small" in texto
    assert "sk-teste" not in texto


def test_cabecalho_indica_modo_debug_pedido_pela_linha_de_comando(monkeypatch):
    from config import load_settings

    settings = load_settings({"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "sk-teste"})
    monkeypatch.setattr(chat, "load_settings", lambda: settings)

    assert "debug" not in chat.header().lower()
    assert "debug" in chat.header(debug=True).lower()


def test_cabecalho_indica_modo_debug(monkeypatch):
    from config import load_settings

    settings = load_settings(
        {"LLM_PROVIDER": "gemini", "GOOGLE_API_KEY": "g-teste", "DEBUG": "true"}
    )
    monkeypatch.setattr(chat, "load_settings", lambda: settings)

    texto = chat.header()

    assert "gemini-3.5-flash-lite" in texto
    assert "debug" in texto.lower()
