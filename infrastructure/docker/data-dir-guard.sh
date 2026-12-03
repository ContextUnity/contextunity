#!/bin/sh
# Usage: data-dir-guard.sh <data-dir> <command> [args...]
# Fail closed before <command> when a persistent volume still holds data written
# by the earlier root-running images: the non-root runtime user could neither
# read Shield's 0600 master key nor write SQLite data. The one-time migration
# keeps every file (including the master key) and only changes ownership.
set -eu

dir="$1"
shift
uid="$(id -u)"
if [ -e "$dir" ] && { [ ! -w "$dir" ] || [ -n "$(find "$dir" ! -user "$uid" -print -quit)" ]; }; then
  echo "$dir contains data not owned by uid $uid (created by an earlier root image)." >&2
  echo "Migrate it once, then restart: docker compose run --rm --no-deps --user 0" \
    "--entrypoint chown <service> -R $uid:$(id -g) $dir" >&2
  exit 78
fi
exec "$@"
