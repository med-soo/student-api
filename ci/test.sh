set -euo pipefail
container=$(docker create "$IMAGE" python -m pytest -q test_app.py --junitxml=/tmp/pytest.xml)
trap 'docker rm -f "$container" >/dev/null' EXIT
docker cp test_app.py "$container:/app/test_app.py"
docker start -a "$container" || true
docker cp "$container:/tmp/pytest.xml" pytest.xml
test "$(docker inspect -f '{{.State.ExitCode}}' "$container")" = 0
docker run --rm "$IMAGE" python -c '
from app import app
client = app.test_client()
assert client.get("/").status_code == 200
r = client.get("/health")
assert r.status_code == 200 and r.get_json()["status"] == "ok"
print("GET / et /health OK")
'
