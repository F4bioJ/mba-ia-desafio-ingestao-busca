"""Testes dos critérios e do laço do scripts/validar_rag.py, sem rede e sem banco."""

import os

import pytest

from validar_rag import CASOS, FRASE_PADRAO, Caso, executar

PERGUNTAS_DO_PLANO = [
    "Qual o faturamento da Empresa SuperTechIABrazil?",
    "Qual o faturamento da Alfa Energia S.A.?",
    "Em que ano foi fundada a Aliança Esportes ME?",
    "Qual o faturamento da Ímpar Varejo EPP?",
    "Qual é a capital da França?",
    "Quantos clientes temos em 2024?",
    "Você acha isso bom ou ruim?",
]


def caso(pergunta):
    return next(c for c in CASOS if c.pergunta == pergunta)


class FakeChain:
    def __init__(self, respostas, erro_em=()):
        self.respostas = respostas
        self.erro_em = set(erro_em)

    def invoke(self, pergunta):
        if pergunta in self.erro_em:
            raise RuntimeError("falha simulada")
        return self.respostas.get(pergunta, "")


def test_casos_sao_as_sete_perguntas_do_plano_na_ordem():
    assert [c.pergunta for c in CASOS] == PERGUNTAS_DO_PLANO


def test_frase_padrao_e_a_do_prompt_template():
    from search import PROMPT_TEMPLATE

    assert FRASE_PADRAO == "Não tenho informações necessárias para responder sua pergunta."
    assert FRASE_PADRAO in PROMPT_TEMPLATE


@pytest.mark.parametrize(
    "pergunta",
    PERGUNTAS_DO_PLANO[4:],
)
def test_fora_do_contexto_aceita_so_a_frase_exata(pergunta):
    """Estrito: a chain já entrega a frase sem aspas, e o validador mede o que o chat mostra."""
    c = caso(pergunta)
    assert c.passou(FRASE_PADRAO)
    assert not c.passou(f'"{FRASE_PADRAO}"')
    assert not c.passou(FRASE_PADRAO + " Paris é a capital.")
    assert not c.passou("Não tenho informações.")


@pytest.mark.parametrize(
    "resposta, esperado",
    [
        ("O faturamento foi de R$ 10.000.000,00.", True),
        ("Cerca de 10 milhões de reais.", True),
        ("R$ 1.000.000,00", False),
        (FRASE_PADRAO, False),
    ],
)
def test_supertech_aceita_10_milhoes_em_qualquer_formato(resposta, esperado):
    assert caso(PERGUNTAS_DO_PLANO[0]).passou(resposta) is esperado


@pytest.mark.parametrize(
    "pergunta, certo, errado",
    [
        (PERGUNTAS_DO_PLANO[1], "R$ 722.875.391,46", "R$ 722.875.391,45"),
        (PERGUNTAS_DO_PLANO[2], "Foi fundada em 2002.", "Foi fundada em 2020."),
        (PERGUNTAS_DO_PLANO[3], "R$ 1.344.116,95", FRASE_PADRAO),
    ],
)
def test_perguntas_do_pdf_exigem_o_valor_exato(pergunta, certo, errado):
    c = caso(pergunta)
    assert c.passou(certo)
    assert not c.passou(errado)


def test_executar_conta_aprovados_e_imprime_o_resultado_de_cada_caso():
    casos = [
        Caso("A?", "contém 'x'", lambda r: "x" in r),
        Caso("B?", "contém 'y'", lambda r: "y" in r),
    ]
    saida = []
    aprovados = executar(FakeChain({"A?": " x \n", "B?": "z"}), casos, print_fn=saida.append)

    assert aprovados == 1
    texto = "\n".join(saida)
    assert "PASSOU" in texto and "FALHOU" in texto
    assert "A?" in texto and "B?" in texto
    assert "z" in texto  # a resposta recebida aparece na falha
    assert "1/2" in texto


def test_executar_trata_erro_da_chain_como_falha_e_segue():
    casos = [
        Caso("A?", "contém 'x'", lambda r: "x" in r),
        Caso("B?", "contém 'x'", lambda r: "x" in r),
    ]
    saida = []
    aprovados = executar(FakeChain({"B?": "x"}, erro_em={"A?"}), casos, print_fn=saida.append)

    assert aprovados == 1
    assert "RuntimeError" in "\n".join(saida)


def test_main_usa_saida_tolerante_e_sai_com_1_sem_chain(monkeypatch, capsys):
    import search
    import validar_rag

    chamadas = []
    monkeypatch.setattr(validar_rag, "saida_tolerante", lambda: chamadas.append("ok"))
    monkeypatch.setattr(search, "search_prompt", lambda **k: None)
    assert validar_rag.main([]) == 1
    assert chamadas == ["ok"]


def test_main_debug_vai_para_a_chain_sem_alterar_o_ambiente(monkeypatch):
    import search
    import validar_rag

    monkeypatch.delenv("DEBUG", raising=False)
    visto = {}

    def fake_search_prompt(question=None, debug=None):
        visto["debug"] = debug
        return None

    monkeypatch.setattr(validar_rag, "saida_tolerante", lambda: None)
    monkeypatch.setattr(search, "search_prompt", fake_search_prompt)
    validar_rag.main(["--debug"])
    assert visto["debug"] is True
    assert "DEBUG" not in os.environ
