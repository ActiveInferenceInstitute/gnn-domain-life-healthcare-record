#!/bin/sh
set -eu
cd "$(dirname "$0")"
case "${1:-check}" in
  quick) exec "${PYTHON:-python3}" -m healthcare_record study fixtures/sequence.json ;;
  check) exec "${PYTHON:-python3}" -m unittest discover -s tests -v ;;
  *) printf "%s\n" "Usage: sh run.sh [quick|check]" >&2; exit 2 ;;
esac
