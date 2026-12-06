#!/bin/sh
set -eu

attempt=1
until python -m naturax_api.migrate; do
  if [ "$attempt" -ge 30 ]; then
    echo "database did not become ready for migrations" >&2
    exit 1
  fi
  echo "migration attempt $attempt failed; retrying in 5s" >&2
  attempt=$((attempt + 1))
  sleep 5
done

echo "starting job worker"
exec python -m naturax_api.worker
