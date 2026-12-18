#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
for app in frontend backend; do
  docker build -t "ghcr.io/rishabh00b/bookstore-$app:exam" "./$app"
done
docker image ls 'ghcr.io/rishabh00b/bookstore-*'
