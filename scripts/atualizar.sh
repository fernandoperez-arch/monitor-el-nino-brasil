#!/bin/sh
# Coleta os dados e remonta o site. Uso: sh scripts/atualizar.sh
set -e
cd "$(dirname "$0")/.."
python3 scripts/coletar.py
python3 scripts/montar.py
