set -euo pipefail
image=$1
k() { sudo -n k3s kubectl -n default "$@"; }
current() { k get deployment student-api -o 'jsonpath={.spec.template.spec.containers[?(@.name=="student-api")].image}'; }
previous=$(current)
test -n "$previous"
echo "Image précédente $previous"
rollout() { k rollout status deployment/student-api --timeout=180s; }
check_api() {
    curl -fsS --max-time 8 http://172.31.17.44:30500/health |
        python3 -c 'import json,sys; assert json.load(sys.stdin)["status"] == "ok"'
}
k set image deployment/student-api student-api="$image"
if rollout && [[ $(current) == "$image" ]] && check_api; then
    echo "Déploiement validé $image"
    exit 0
fi
echo "Échec de validation" >&2
if [[ $(current) == "$image" ]]; then
    k set image deployment/student-api student-api="$previous"
    rollout
    check_api
    echo "Image précédente rétablie"
fi
exit 1

