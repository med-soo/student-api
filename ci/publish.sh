set -euo pipefail
config=$(mktemp -d)
trap 'rm -rf "$config"' EXIT
export DOCKER_CONFIG="$config"
if command -v cygpath >/dev/null; then export DOCKER_CONFIG="$(cygpath -w "$config")"; fi
printf '%s' "$DH_TOKEN" | docker login -u "$DH_USER" --password-stdin
docker push "$IMAGE"
