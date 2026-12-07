#!/bin/sh
# Esegue i test nel container: lo stage "test" del Dockerfile. Gli argomenti passano a pytest.
set -eu
cd "$(dirname "$0")/.."
docker build --target test -t burnarr-test .
exec docker run --rm burnarr-test "$@"
