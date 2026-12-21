#!/bin/sh
# Executar na sessão de desenvolvimento. Nenhum serviço de sistema é instalado.
set -eu
umask 077
cd "$(dirname "$0")"
export HOME="$PWD/.privado/llm"
export OLLAMA_MODELS="$HOME/models"
export OLLAMA_HOST=127.0.0.1:11434
export OLLAMA_NO_CLOUD=1
export OLLAMA_NUM_PARALLEL=1
export OLLAMA_MAX_LOADED_MODELS=1
export OLLAMA_NOHISTORY=1
export OLLAMA_CONTEXT_LENGTH=2048
case "${1:-serve}" in
  serve) exec "$HOME/bin/ollama" serve ;;
  pull) exec "$HOME/bin/ollama" pull qwen2.5:0.5b ;;
  *) echo "Use serve ou pull" >&2; exit 2 ;;
esac
