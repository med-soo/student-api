set -euo pipefail
if command -v cygpath >/dev/null; then
    KEY=$(cygpath -u "$KEY")
    HOSTS=$(cygpath -u "$HOSTS")
fi
ssh -o BatchMode=yes -o IdentitiesOnly=yes -o ConnectTimeout=12 \
    -o StrictHostKeyChecking=yes -o "UserKnownHostsFile=$HOSTS" \
    -i "$KEY" "$LOGIN@13.61.183.117" "bash -s -- $IMAGE" < ci/deploy.sh
