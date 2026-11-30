"""Chat no terminal sobre o PDF ingerido.

Uso: python src/chat.py [--debug]

Cada pergunta vai sozinha para a chain do search.py (sem memória de conversa).
Encerra com 'sair', 'exit', 'quit', Ctrl+C ou Ctrl+D/Ctrl+Z. Ver docs/adr/0009.
"""

from __future__ import annotations

import argparse
import os
import sys

from config import collection_name, load_settings
from search import search_prompt

EXIT_WORDS = {"sair", "exit", "quit"}
DESPEDIDA = "Até logo."


def header() -> str:
    """Provedor, modelos e collection em uso (sem a chave)."""
    s = load_settings()
    linhas = [
        f"Chat RAG · provedor {s.provider} · chat {s.chat_model} · embeddings {s.embedding_model}",
        f"Collection {collection_name(s)}" + (" · modo debug ativo" if s.debug else ""),
    ]
    return "\n".join(linhas)


def run_chat(chain, input_fn=input, print_fn=print) -> None:
    """Loop PERGUNTA / RESPOSTA até 'sair', EOF ou Ctrl+C."""
    print_fn("Faça sua pergunta (digite 'sair' para encerrar):\n")
    while True:
        try:
            pergunta = input_fn("PERGUNTA: ").strip()
        except (EOFError, KeyboardInterrupt):
            print_fn(f"\n{DESPEDIDA}")
            return

        if not pergunta:
            continue
        if pergunta.lower() in EXIT_WORDS:
            print_fn(DESPEDIDA)
            return

        try:
            resposta = chain.invoke(pergunta).strip()
        except KeyboardInterrupt:
            print_fn(f"\n{DESPEDIDA}")
            return
        except Exception as exc:
            resposta = f"[erro ao consultar o modelo: {type(exc).__name__}: {exc}]"
        print_fn(f"RESPOSTA: {resposta}\n")


def _parse_args(argv):
    parser = argparse.ArgumentParser(description="Chat no terminal sobre o PDF ingerido.")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="mostra os 10 trechos recuperados, com score e página (equivale a DEBUG=true)",
    )
    return parser.parse_args(argv)


def _saida_tolerante() -> None:
    """Com a saída redirecionada no Windows (cp1252), um caractere fora do encoding
    viraria UnicodeEncodeError e derrubaria o chat. Troca o caractere por '?'."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def main(argv=None) -> int:
    _saida_tolerante()
    args = _parse_args(argv)
    if args.debug:
        # O load_dotenv não sobrescreve variáveis já definidas, então isto vence o .env.
        os.environ["DEBUG"] = "true"

    chain = search_prompt()

    if not chain:
        print("Não foi possível iniciar o chat. Verifique os erros de inicialização.")
        return 1

    print(header() + "\n")
    run_chat(chain)
    return 0


if __name__ == "__main__":
    sys.exit(main())
