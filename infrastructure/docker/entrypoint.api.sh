#!/bin/sh
set -eu

echo "applying database migrations"
python -m naturax_api.migrate

echo "starting API"
exec "$@"
