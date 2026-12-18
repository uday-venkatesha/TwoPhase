#!/bin/sh
# Read-only checks against real containers; no application schema is created here.
set -eu
cd "$(dirname "$0")/.."
docker compose config --quiet

relay_pg_check=$(docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At' <<'SQL'
SELECT current_setting('server_version_num') = '160016'
   AND current_setting('TimeZone') = 'UTC'
   AND EXISTS (
       SELECT 1 FROM pg_available_extensions
       WHERE name = 'vector' AND default_version = '1.0.0'
   );
SQL
)
if [ "$relay_pg_check" != "t" ]; then
    echo "Postgres version, timezone or pgvector availability check failed" >&2
    exit 1
fi
echo "Postgres 16.16: ready (pgvector 1.0.0 available, UTC)"

relay_redis_ping=$(docker compose exec -T redis redis-cli PING)
test "$relay_redis_ping" = "PONG"
relay_redis_version=$(docker compose exec -T redis redis-server --version)
case "$relay_redis_version" in
    *"v=7.4.12 "*) echo "Redis 7.4.12: PONG" ;;
    *) echo "Unexpected Redis version: $relay_redis_version" >&2; exit 1 ;;
esac
