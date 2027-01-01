#!/bin/bash
set -eu
for py in python3 python3.14 python3.13 python3.12 python3.11; do
  if "$py" -c 'import tomllib' 2>/dev/null; then
    exec "$py" -I -B scripts/run.py "$1"
  fi
done
echo "Python 3.11 or newer required; exit=1"
exit 1
