#!/usr/bin/env bash
# Export only the selected entry and its transitive source dependencies.
set -eu
cd "$(dirname "$0")/.."
if [[ $# != 2 || ( $1 != workbuddy && $1 != skland ) || $2 != /* || -e $2 ]]; then
  echo 'usage: bash standalone/export.sh workbuddy|skland /absolute/new-directory' >&2
  exit 2
fi
mkdir -p -- "$2"
if [[ $1 == workbuddy ]]; then
  cp --parents LICENSE package.json standalone/accounts.py standalone/{daily,workbuddy}.mjs \
    lib/{tz,lock,paths,checkin-secrets}.js lib/providers/{base,buddy,buddy-login,codearts-login}.js "$2/"
else
  cp --parents LICENSE package.json standalone/accounts.py standalone/daily.mjs lib/{tz,lock}.js "$2/"
  cp --parents standalone/skland/{checkin.py,package.json,package-lock.json,provider.mjs,provider.test.mjs,scan.mjs,scan.test.mjs,storage.mjs,worker.mjs,test_checkin.py,README.md,flow.json} "$2/"
fi
