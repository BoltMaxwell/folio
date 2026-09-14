#!/bin/sh
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  printf 'Complete the setup in README.md first.\n'
  exit 1
fi
exec .venv/bin/python scripts/connect_chatgpt.py
