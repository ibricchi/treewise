#!/bin/sh
set -eu

DATA_DIR="${TREEWISE_DATA_DIR:-/data}"

if [ "$(id -u)" = "0" ]; then
    mkdir -p "$DATA_DIR"
    chown -R treewise:treewise "$DATA_DIR"
    exec gosu treewise "$@"
fi

exec "$@"
