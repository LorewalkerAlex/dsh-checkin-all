#!/usr/bin/env bash
# Export only the selected entry and its transitive source dependencies.
set -eu
cd "$(dirname "$0")/.."
if [[ $# != 2 || $1 != workbuddy || $2 != /* || -e $2 ]]; then
  echo 'usage: bash standalone/export.sh workbuddy /absolute/new-directory' >&2
  exit 2
fi
mkdir -p -- "$2"
cp --parents LICENSE package.json standalone/accounts.py standalone/{daily,workbuddy}.mjs \
  lib/{tz,lock,paths,checkin-secrets}.js lib/providers/{base,buddy,buddy-login,codearts-login}.js "$2/"
