#!/usr/bin/env bash
# Install or update the whole system on a fresh Ubuntu server, as root:
#   curl -fsSL https://raw.githubusercontent.com/huqun845-cpu/fang/feat/listing-collector-frontend/deploy/install.sh | bash
# Run it again at any time to update to the latest code; data and passwords are kept.
set -euo pipefail
REPO="${REPO:-https://github.com/huqun845-cpu/fang.git}"
BRANCH="${BRANCH:-feat/listing-collector-frontend}"
DIR="${DIR:-/opt/fang}"

if ! command -v docker >/dev/null 2>&1; then
  echo "== Installing Docker"
  curl -fsSL https://get.docker.com | sh
fi
command -v git >/dev/null 2>&1 || { apt-get update -y && apt-get install -y git; }

# Ban IPs that keep failing SSH logins (on whatever port sshd really listens on)
if ! command -v fail2ban-client >/dev/null 2>&1; then
  echo "== Installing fail2ban for SSH"
  apt-get update -y && apt-get install -y fail2ban
  SSH_PORT="$(sshd -T 2>/dev/null | awk '/^port /{print $2; exit}')"
  printf '[sshd]\nenabled = true\nport = %s\nmaxretry = 6\nbantime = 1h\n' "${SSH_PORT:-22}" > /etc/fail2ban/jail.d/sshd.local
  systemctl enable --now fail2ban >/dev/null 2>&1 || true
  systemctl restart fail2ban >/dev/null 2>&1 || true
fi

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

IP="$(curl -fsS -4 https://ifconfig.me 2>/dev/null || hostname -I | awk '{print $1}')"
# HTTPS needs a name: <ip-with-dashes>.sslip.io always points at this server's IP, so Caddy can
# get a free certificate for it. Set SITE_HOST in deploy/.env to use your own domain instead,
# or SITE_HOST=:80 for plain HTTP (the site password then travels unencrypted).
if ! grep -q '^SITE_HOST=' .env; then
  echo "SITE_HOST=${IP//./-}.sslip.io" >> .env
fi
SITE_HOST="$(grep '^SITE_HOST=' .env | cut -d= -f2-)"

echo "== Writing the Caddy config (sign-in is the app's own login page)"
cat > Caddyfile <<CADDY
$SITE_HOST {
	encode gzip
	header {
		Strict-Transport-Security "max-age=31536000"
		X-Content-Type-Options nosniff
		X-Frame-Options DENY
		Referrer-Policy strict-origin-when-cross-origin
		-Server
	}
	reverse_proxy web:3000
}
CADDY

echo "== Building and starting (the first build takes a few minutes)"
docker compose -f compose.server.yml --env-file .env up -d --build
docker image prune -f >/dev/null 2>&1 || true

if [ "$SITE_HOST" = ":80" ]; then URL="http://$IP"; else URL="https://$SITE_HOST"; fi
echo
echo "Done. Open $URL"
echo "  (the first visit can take a minute while the HTTPS certificate is issued;"
echo "   ports 80 and 443 must be open in the server's firewall)"
echo "  Admin password (for the settings page): $SITE_PASSWORD"
echo "  Site login is off; switch it on under Short stays → Settings (default admin / 123456)."
echo "The admin password on the settings page is the same password."
echo "Logs: cd $DIR/deploy && docker compose -f compose.server.yml logs -f api"
