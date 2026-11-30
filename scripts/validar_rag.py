"""Validação ponta a ponta do RAG, com o banco e a API reais.

Uso: python scripts/validar_rag.py [--provider openai|gemini] [--debug]

Faz 7 perguntas conhecidas pela mesma chain do chat (search_prompt) e confere
cada resposta: 4 com o valor que está no PDF e 3 fora do contexto, que devem
devolver a frase padrão exata do prompt. Sai com código 0 só se todas passarem.
Precisa da ingestão feita para o provedor escolhido (python src/ingest.py).
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

FRASE_PADRAO = "Não tenho informações necessárias para responder sua pergunta."
ASPAS = "\"'“”‘’"


def normalizar(texto: str) -> str:
    """Tira espaços e aspas das pontas (o modelo às vezes repete as aspas do prompt)."""
    return texto.strip().strip(ASPAS).strip()


@dataclass(frozen=True)
class Caso:
    pergunta: str
    criterio: str
    passou: Callable[[str], bool]


def _contem(valor: str) -> Callable[[str], bool]:
    return lambda resposta: valor in resposta


def _frase_padrao(resposta: str) -> bool:
    return normalizar(resposta) == FRASE_PADRAO


def _dez_milhoes(resposta: str) -> bool:
    return "10.000.000" in resposta or ("10" in resposta and "milh" in resposta.lower())


CASOS = [
    Caso(
        "Qual o faturamento da Empresa SuperTechIABrazil?",
        'contém "10.000.000" ou "10 ... milhões"',
        _dez_milhoes,
    ),
    Caso(
        "Qual o faturamento da Alfa Energia S.A.?",
        'contém "722.875.391,46"',
        _contem("722.875.391,46"),
    ),
    Caso(
        "Em que ano foi fundada a Aliança Esportes ME?",
        'contém "2002" (testa a leitura das colunas da tabela)',
        _contem("2002"),
    ),
    Caso(
        "Qual o faturamento da Ímpar Varejo EPP?",
        'contém "1.344.116,95" (fim do PDF, nome com acento)',
        _contem("1.344.116,95"),
    ),
    Caso("Qual é a capital da França?", "frase padrão exata", _frase_padrao),
    Caso("Quantos clientes temos em 2024?", "frase padrão exata", _frase_padrao),
    Caso("Você acha isso bom ou ruim?", "frase padrão exata", _frase_padrao),
]


def executar(chain, casos=CASOS, print_fn=print) -> int:
    """Roda cada caso na chain, imprime PASSOU/FALHOU e devolve quantos passaram."""
    aprovados = 0
    total = len(casos)
    for i, caso in enumerate(casos, start=1):
        inicio = time.perf_counter()
        try:
            resposta = chain.invoke(caso.pergunta).strip()
            ok = caso.passou(resposta)
        except Exception as exc:
            resposta = f"[erro: {type(exc).__name__}: {exc}]"
            ok = False
        segundos = time.perf_counter() - inicio
        aprovados += ok

        print_fn(f"[{i}/{total}] {'PASSOU' if ok else 'FALHOU'}  {caso.pergunta}  ({segundos:.1f} s)")
        print_fn(f"      critério: {caso.criterio}")
        print_fn(f"      resposta: {resposta}\n")

    print_fn(f"Resultado: {aprovados}/{total} casos passaram.")
    return aprovados


def _parse_args(argv):
    parser = argparse.ArgumentParser(description="Validação ponta a ponta do RAG.")
    parser.add_argument(
        "--provider",
        choices=("openai", "gemini"),
        help="força o provedor (equivale a LLM_PROVIDER; vence o .env)",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="mostra os trechos recuperados de cada pergunta (equivale a DEBUG=true)",
    )
    return parser.parse_args(argv)


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    args = _parse_args(argv)
    # O load_dotenv não sobrescreve variáveis já definidas, então isto vence o .env.
    if args.provider:
        os.environ["LLM_PROVIDER"] = args.provider
    if args.debug:
        os.environ["DEBUG"] = "true"

    from chat import header
    from search import search_prompt

    chain = search_prompt()
    if not chain:
        print("Não foi possível iniciar a validação. Verifique os erros acima.")
        return 1

    print(header() + "\n")
    aprovados = executar(chain)
    return 0 if aprovados == len(CASOS) else 1


if __name__ == "__main__":
    sys.exit(main())
