#!/bin/sh
# Start the API. ONE worker: jobs and the restored-SQL cache live in this process's memory.
set -eu

PROXY_FLAGS=""
if [ "${TRUST_PROXY:-false}" = "true" ]; then
  # Requests arrive through the web container: trust its X-Forwarded-For for client IPs.
  PROXY_FLAGS="--proxy-headers --forwarded-allow-ips=${FORWARDED_ALLOW_IPS:-*}"
fi

# shellcheck disable=SC2086
exec uvicorn app.main:create_app --factory \
  --host 0.0.0.0 --port 8080 --workers 1 \
  --no-access-log --no-server-header $PROXY_FLAGS
