#!/bin/sh
cd "$(dirname "$0")" || exit 1
python3 scripts/setup.py --install
status=$?
printf '\nPress Enter to close.\n'
read -r answer
exit "$status"
