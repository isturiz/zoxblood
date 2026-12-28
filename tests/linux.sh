#!/bin/sh
# Builds zoxblood in a Linux container and tests it there, in all the shells.
set -e
cd "$(dirname "$0")/.."
docker build -q -t zoxblood-dev -f tests/Dockerfile tests >/dev/null
exec docker run --rm -v "$PWD:/src:ro" zoxblood-dev sh -c '
    set -e
    cp -r /src/src /src/tests /src/contrib /src/package.blood /work/
    blood test >&2
    blood build --release --lto full --opt s zoxblood.main -o build/zoxblood >&2
    python3 tests/integration.py "$@"' sh "$@"
