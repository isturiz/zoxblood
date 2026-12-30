#!/bin/sh
# Builds zoxblood in a Linux container and tests it there, in all the shells.
# With STATIC=1 it's the program that's released, which is left in build/linux.
set -e
cd "$(dirname "$0")/.."
blood=$(sed -n 's/.*toolchain: "\(.*\)".*/\1/p' package.blood)
docker build -q -t zoxblood-dev --build-arg BLOOD="$blood" -f tests/Dockerfile tests >/dev/null
mkdir -p build/linux
exec docker run --rm -e STATIC -v "$PWD:/src:ro" -v "$PWD/build/linux:/out" zoxblood-dev sh -c '
    set -e
    cp -r /src/src /src/tests /src/contrib /src/package.blood /work/
    blood test >&2
    target=
    if [ -n "$STATIC" ]; then
        # For any x86-64, not only recent ones.
        export BLOOD_CPU=generic
        target="--target $(uname -m)-unknown-linux-musl"
    fi
    blood build --release --lto full --opt s $target zoxblood.main -o build/zoxblood >&2
    python3 tests/integration.py "$@"
    [ -z "$STATIC" ] || cp build/zoxblood /out/' sh "$@"
