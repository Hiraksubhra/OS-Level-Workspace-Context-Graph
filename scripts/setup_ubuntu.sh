#!/usr/bin/env bash
# Reproducible Ubuntu 24.04 environment setup for Workspace Context Graph.
set -euo pipefail

sudo apt update
sudo apt install -y git curl build-essential python3-pip sqlite3 jq hyperfine stress-ng \
  ca-certificates

if ! command -v docker >/dev/null 2>&1; then
  sudo install -m 0755 -d /etc/apt/keyrings
  sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  sudo chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}") stable" \
    | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
  sudo apt update
  sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  sudo usermod -aG docker "$USER"
  echo "Added $USER to docker group. Log out and back in before running Docker tests."
fi

if [ ! -d ".venv" ]; then
  python3.12 -m venv .venv
fi
source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[dev]"

echo "Pre-pulling lightweight benchmark images..."
docker pull nginx:alpine || true
docker pull redis:alpine || true
docker pull postgres:16-alpine || true

echo "Setup complete."
