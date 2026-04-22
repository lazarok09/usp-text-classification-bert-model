#!/usr/bin/env bash
set -euo pipefail

# Exporta um Markdown para DOCX usando o template institucional do TCC.
#
# Uso:
#   scripts/export_tcc_docx.sh [input_md] [output_docx]
#
# Exemplo:
#   scripts/export_tcc_docx.sh docs/tcc_final_completo.md docs/tcc_final_completo.docx
#
# Requisitos:
#   - pandoc instalado
#   - arquivo de template docs/Template TCC_PT.docx

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INPUT_MD="${1:-$ROOT_DIR/docs/tcc_final_completo.md}"
OUTPUT_DOCX="${2:-$ROOT_DIR/docs/tcc_final_completo.docx}"
REFERENCE_DOC="$ROOT_DIR/docs/Template TCC_PT.docx"
PANDOC_DEFAULTS="$ROOT_DIR/docs/pandoc/tcc-word.yaml"

if ! command -v pandoc >/dev/null 2>&1; then
  echo "Erro: pandoc não encontrado. Instale o pandoc e tente novamente."
  exit 1
fi

if [[ ! -f "$INPUT_MD" ]]; then
  echo "Erro: arquivo de entrada não encontrado: $INPUT_MD"
  exit 1
fi

if [[ ! -f "$REFERENCE_DOC" ]]; then
  echo "Erro: template DOCX não encontrado: $REFERENCE_DOC"
  exit 1
fi

mkdir -p "$(dirname "$OUTPUT_DOCX")"

pandoc "$INPUT_MD" \
  --defaults "$PANDOC_DEFAULTS" \
  --reference-doc "$REFERENCE_DOC" \
  --output "$OUTPUT_DOCX"

echo "DOCX gerado com sucesso: $OUTPUT_DOCX"
