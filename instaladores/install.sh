#!/usr/bin/env sh
set -eu
project_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
python3 -m pip install --user "$project_dir"
printf '%s\n' 'Mini instalado. Verifique se o diretório de scripts do Python está no PATH.'

