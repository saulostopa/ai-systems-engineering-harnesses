#!/usr/bin/env bash
# Publica o pacote no ambiente indicado.
set -euo pipefail

target="${1:?informe o ambiente}"
echo "publicando em ${target}"
uv build
uv run python -m twine check dist/*
