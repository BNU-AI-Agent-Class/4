#!/usr/bin/env bash
set -euo pipefail

ROOT=/srv/qiming-agent-core
APP="$ROOT/app"
DATA="$ROOT/data"
STAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP="$ROOT/backups/$STAMP"

mkdir -p "$BACKUP"
tar -czf "$BACKUP/app_before.tgz" -C "$APP" 3_prompt 11_src 13_backend_api 14_deploy pyproject.toml 2>/dev/null || true
cp -a /etc/systemd/system/qiming-*.service /etc/systemd/system/qiming-*.timer "$BACKUP/" 2>/dev/null || true
cp -a /etc/caddy/Caddyfile "$BACKUP/Caddyfile"

if ! id qiming >/dev/null 2>&1; then
  useradd --system --home-dir "$ROOT" --shell /usr/sbin/nologin qiming
fi
usermod -a -G systemd-journal qiming

tar -xzf /tmp/qiming-code.tgz -C "$APP"
rm -rf "$ROOT/admin-dist.new"
mkdir -p "$ROOT/admin-dist.new"
tar -xzf /tmp/qiming-admin-dist.tgz -C "$ROOT/admin-dist.new"
if [ -d "$ROOT/admin-dist" ]; then
  mv "$ROOT/admin-dist" "$BACKUP/admin-dist"
fi
mv "$ROOT/admin-dist.new" "$ROOT/admin-dist"

install -m 0644 "$APP/14_deploy/qiming-agent-core.service.example" /etc/systemd/system/qiming-agent-core.service
install -m 0644 "$APP/14_deploy/qiming-heartbeat.service.example" /etc/systemd/system/qiming-heartbeat.service
install -m 0644 "$APP/14_deploy/qiming-tool-worker.service.example" /etc/systemd/system/qiming-tool-worker.service
install -m 0644 "$APP/14_deploy/qiming-prompt-patch-worker.service.example" /etc/systemd/system/qiming-prompt-patch-worker.service
install -m 0440 "$APP/14_deploy/qiming-sudoers.example" /etc/sudoers.d/qiming-agent-core
visudo -cf /etc/sudoers.d/qiming-agent-core

if ! grep -q 'http://admin.dream.qimingbot.com' /etc/caddy/Caddyfile; then
  cat >> /etc/caddy/Caddyfile <<'CADDY'

# BEGIN QIMING_ADMIN
http://admin.dream.qimingbot.com {
    root * /srv/qiming-agent-core/admin-dist
    encode gzip zstd

    handle /api/* {
        reverse_proxy 127.0.0.1:8000
    }

    handle {
        try_files {path} /index.html
        file_server
    }
}
# END QIMING_ADMIN
CADDY
fi

if ! grep -q 'handle_path /admin/\*' /etc/caddy/Caddyfile; then
  python3 - <<'PY'
from pathlib import Path
path = Path("/etc/caddy/Caddyfile")
text = path.read_text(encoding="utf-8")
needle = "http://dream.qimingbot.com {\n\troot * /srv/qiming-agent-core/frontend-dist\n\tencode gzip zstd\n"
addition = needle + "\n\tredir /admin /admin/\n\n\thandle_path /admin/* {\n\t\troot * /srv/qiming-agent-core/admin-dist\n\t\ttry_files {path} /index.html\n\t\tfile_server\n\t}\n"
if needle not in text:
    raise SystemExit("dream host block not found")
path.write_text(text.replace(needle, addition, 1), encoding="utf-8")
PY
fi

chown -R qiming:qiming "$APP" "$DATA" "$ROOT/admin-dist" "$ROOT/logs"
find "$ROOT/admin-dist" -type d -exec chmod 755 {} +
find "$ROOT/admin-dist" -type f -exec chmod 644 {} +

PYTHONPATH="$APP/11_src:$APP/13_backend_api" \
QIMING_PROJECT_ROOT="$APP" \
QIMING_DATA_ROOT="$DATA" \
"$ROOT/venv/bin/python" -m compileall -q "$APP/11_src/qiming_core" "$APP/13_backend_api/app"

caddy fmt --overwrite /etc/caddy/Caddyfile
caddy validate --config /etc/caddy/Caddyfile
systemctl daemon-reload
systemctl restart qiming-agent-core
systemctl reload caddy
systemctl restart qiming-tool-worker.timer qiming-prompt-patch-worker.timer qiming-heartbeat.timer

sleep 2
curl --fail --silent http://127.0.0.1:8000/api/health
echo
echo "backup=$BACKUP"
