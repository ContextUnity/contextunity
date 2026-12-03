# Sourced by Compose harnesses: export local-dev.env values that are not already set, then
# require URL-safe passwords, because Compose embeds them verbatim in redis:// and postgresql:// URLs.
while IFS='=' read -r name value; do
  case "$name" in '' | \#*) continue ;; esac
  [ -n "${!name:-}" ] || export "$name=$value"
  case "$name" in *PASSWORD) [[ "${!name}" =~ ^[A-Za-z0-9._~-]+$ ]] || { echo "$name must use only [A-Za-z0-9._~-]" >&2; exit 2; } ;; esac
done < "$(dirname "${BASH_SOURCE[0]}")/local-dev.env"
