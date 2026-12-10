#!/usr/bin/env bash
# Does a paused container keep its published port?
set -euo pipefail

PORT=18080
CONTAINER="wcg-port-test"

cleanup() {
  docker unpause "$CONTAINER" >/dev/null 2>&1 || true
  docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
}
trap cleanup EXIT

docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
docker run -d --name "$CONTAINER" -p "${PORT}:80" nginx:alpine >/dev/null
sleep 1

echo "== docker server version"
docker version --format '{{.Server.Version}}'
if [ -r /etc/docker/daemon.json ]; then
  echo "== /etc/docker/daemon.json"
  cat /etc/docker/daemon.json
fi

echo "== before pause: listeners on ${PORT}"
ss -ltn "sport = :${PORT}"

docker pause "$CONTAINER" >/dev/null
echo "== after pause: listeners on ${PORT}"
ss -ltn "sport = :${PORT}"

echo "== try to bind another listener on ${PORT}"
if python3 -c "import socket; s = socket.socket(); s.bind(('0.0.0.0', ${PORT})); s.close()" 2>/dev/null; then
  echo "RESULT: port was FREE while the container was paused"
else
  echo "RESULT: port STILL HELD while the container was paused (bind failed)"
fi

echo "== does the paused container answer?"
curl -s -m 2 -o /dev/null -w "HTTP %{http_code}\n" "http://localhost:${PORT}" \
  || echo "no response within 2 s (frozen process)"
