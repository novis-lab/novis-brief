#!/bin/bash
cd "$(dirname "$0")" || exit 1
for p in python3.13 python3.12 python3.11 python3; do
 if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys;sys.exit(sys.version_info<(3,11))' 2>/dev/null; then
  "$p" start.py
  status=$?
  if [ "$status" -ne 0 ]; then read -r -p "Appuie sur Entrée pour fermer…"; fi
  exit "$status"
 fi
done
printf 'Python 3.11 ou plus récent est nécessaire. Consulte README.md.\n'
read -r -p 'Appuie sur Entrée pour fermer…'
