"""Chat no terminal sobre o PDF ingerido.

Uso: python src/chat.py [--debug]

Cada pergunta vai sozinha para a chain do search.py (sem memória de conversa).
Encerra com 'sair', 'exit', 'quit', Ctrl+C ou Ctrl+D/Ctrl+Z. Ver docs/adr/0009.
"""

from __future__ import annotations

import argparse
import sys

from config import collection_name, load_settings, saida_tolerante, short_error
from search import search_prompt

EXIT_WORDS = {"sair", "exit", "quit"}
DESPEDIDA = "Até logo."


def header(debug: bool = False) -> str:
    """Provedor, modelos e collection em uso (sem a chave).

    `debug=True` indica o modo debug pedido por --debug; sem ele, vale o DEBUG do .env.
    """
    s = load_settings()
    linhas = [
        f"Chat RAG · provedor {s.provider} · chat {s.chat_model} · embeddings {s.embedding_model}",
        f"Collection {collection_name(s)}" + (" · modo debug ativo" if debug or s.debug else ""),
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
            resposta = f"[erro ao consultar o modelo: {short_error(exc)}]"
        print_fn(f"RESPOSTA: {resposta}\n")


def _parse_args(argv):
    parser = argparse.ArgumentParser(description="Chat no terminal sobre o PDF ingerido.")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="mostra os 10 trechos recuperados, com score e página (equivale a DEBUG=true)",
    )
    return parser.parse_args(argv)


def main(argv=None) -> int:
    saida_tolerante()
    args = _parse_args(argv)
    # --debug liga o modo debug; sem a flag, None deixa o search_prompt usar o DEBUG do .env.
    chain = search_prompt(debug=True if args.debug else None)

    if not chain:
        print("Não foi possível iniciar o chat. Verifique os erros de inicialização.")
        return 1

    print(header(debug=args.debug) + "\n")
    run_chat(chain)
    return 0


if __name__ == "__main__":
    sys.exit(main())
