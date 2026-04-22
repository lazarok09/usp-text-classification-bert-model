# -*- coding: utf-8 -*-
"""
CLI para o pipeline em ``scripts/``:

- ``dataset`` — atualiza ``csv_dataset.csv`` a partir de ``raw_dataset.txt`` (mojibake).
- ``classify`` — executa ``classify_bertimbau.py`` (prioriza ``web/database/output.csv`` do frontend; senão ``scripts/baseline_dataset.csv``).

Uso (funciona a partir de ``scripts/`` ou da raiz do repo)::

    python main.py                  # menu interativo
    python main.py dataset
    python main.py classify
    python scripts/main.py classify   # exemplo a partir da raiz
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
RAW_DATASET = SCRIPT_DIR / "raw_dataset.txt"
CSV_DATASET = SCRIPT_DIR / "csv_dataset.csv"


def corrigir_mojibake(texto: str) -> str:
    try:
        return texto.encode("latin1").decode("utf-8")
    except UnicodeError:
        return texto


def update_dataset() -> None:
    """Opção 1: raw_dataset.txt → csv_dataset.csv"""
    if not RAW_DATASET.is_file():
        raise FileNotFoundError(
            f"Arquivo de entrada não encontrado: {RAW_DATASET}\n"
            "Coloque o texto bruto em raw_dataset.txt (mesma pasta que main.py)."
        )
    with open(RAW_DATASET, "r", encoding="utf-8", errors="ignore") as txt_file, open(
        CSV_DATASET, "w", newline="", encoding="utf-8-sig"
    ) as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(["frase"])
        for linha in txt_file:
            linha = linha.strip()
            if linha:
                linha_corrigida = corrigir_mojibake(linha)
                writer.writerow([linha_corrigida])
    print(f"Dataset atualizado: {CSV_DATASET}")


def _ensure_scripts_on_path() -> None:
    """Garante import de ``classify_bertimbau`` mesmo quando o IDE/cwd não é ``scripts/``."""
    root = str(SCRIPT_DIR)
    if root not in sys.path:
        sys.path.insert(0, root)


def run_classification() -> None:
    """Opção 2: treino/avaliação BERTimbau e gravação em classification_runs/."""
    _ensure_scripts_on_path()
    try:
        import classify_bertimbau
    except ImportError as e:
        print(
            "Falha ao importar o classificador (torch/transformers ou módulo em falta).\n"
            f"  Pasta esperada do módulo: {SCRIPT_DIR}\n"
            "  Instale: pip install -r requirements.txt (recomendado: venv em scripts/.venv)\n"
            f"  Erro: {e}",
            file=sys.stderr,
        )
        raise SystemExit(1) from e
    classify_bertimbau.main()


def interactive_menu() -> None:
    print()
    print("  1) Atualizar dataset (raw_dataset.txt → csv_dataset.csv)")
    print("  2) Rodar classificação BERTimbau (web/database/output.csv → classification_runs/)")
    print("  0) Sair")
    print()
    choice = input("Escolha [0-2]: ").strip()
    if choice == "1":
        update_dataset()
    elif choice == "2":
        run_classification()
    elif choice == "0":
        return
    else:
        print("Opção inválida.", file=sys.stderr)
        raise SystemExit(1)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Pipeline: atualizar CSV bruto ou rodar classificação BERTimbau."
    )
    sub = parser.add_subparsers(dest="command", metavar="COMANDO")
    sub.add_parser("dataset", help="Atualiza csv_dataset.csv a partir de raw_dataset.txt")
    sub.add_parser(
        "classify",
        help="Executa classify_bertimbau (métricas em classification_runs/<run_id>/)",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    argv = argv if argv is not None else sys.argv[1:]
    if not argv:
        interactive_menu()
        return
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "dataset":
        update_dataset()
    elif args.command == "classify":
        run_classification()
    else:
        parser.print_help()
        raise SystemExit(1)


if __name__ == "__main__":
    main()
