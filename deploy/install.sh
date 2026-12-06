#!/usr/bin/env bash
# Install or update the whole system on a fresh Ubuntu server, as root:
#   curl -fsSL https://raw.githubusercontent.com/huqun845-cpu/fang/feat/listing-collector-frontend/deploy/install.sh | bash
# Run it again at any time to update to the latest code; data and passwords are kept.
set -euo pipefail
REPO="${REPO:-https://github.com/huqun845-cpu/fang.git}"
BRANCH="${BRANCH:-feat/listing-collector-frontend}"
DIR="${DIR:-/opt/fang}"
SITE_USER="${SITE_USER:-admin}"

if ! command -v docker >/dev/null 2>&1; then
  echo "== Installing Docker"
  curl -fsSL https://get.docker.com | sh
fi
command -v git >/dev/null 2>&1 || { apt-get update -y && apt-get install -y git; }

if [ -d "$DIR/.git" ]; then
  echo "== Updating code"
  git -C "$DIR" fetch --depth 1 origin "$BRANCH"
  git -C "$DIR" checkout -B "$BRANCH" FETCH_HEAD
else
  echo "== Downloading code"
  git clone --depth 1 --branch "$BRANCH" "$REPO" "$DIR"
fi
cd "$DIR/deploy"

rand() { head -c 48 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c "$1"; }
if [ ! -f .env ]; then
  SITE_PASSWORD="$(rand 16)"
  cat > .env <<ENV
POSTGRES_PASSWORD=$(rand 32)
SITE_PASSWORD=$SITE_PASSWORD
ADMIN_PASSWORD=$SITE_PASSWORD
CORS_ORIGINS=http://localhost
# Optional: the Firecrawl key can also be set later on the /stays/settings page.
FIRECRAWL_API_KEY=
ENV
  chmod 600 .env
fi
SITE_PASSWORD="$(grep '^SITE_PASSWORD=' .env | cut -d= -f2-)"

echo "== Writing the site password into Caddy"
HASH="$(docker run --rm caddy:2 caddy hash-password --plaintext "$SITE_PASSWORD")"
cat > Caddyfile <<CADDY
:80 {
	encode gzip
	basic_auth {
		$SITE_USER $HASH
	}
	reverse_proxy web:3000
}
CADDY

echo "== Building and starting (the first build takes a few minutes)"
docker compose -f compose.server.yml --env-file .env up -d --build
docker image prune -f >/dev/null 2>&1 || true

IP="$(curl -fsS -4 https://ifconfig.me 2>/dev/null || hostname -I | awk '{print $1}')"
echo
echo "Done. Open http://$IP"
echo "  User:     $SITE_USER"
echo "  Password: $SITE_PASSWORD"
echo "The admin password on the settings page is the same password."
echo "Logs: cd $DIR/deploy && docker compose -f compose.server.yml logs -f api"
