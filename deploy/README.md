# Deploy — alexbottest.ru/roshim

Three steps. Each requires sudo. Run them from this directory on the server.

```bash
cd /home/alex2061/projects/roshim/deploy
```

## 1. Install systemd unit

```bash
sudo install -m 644 roshim.service /etc/systemd/system/roshim.service
sudo systemctl daemon-reload
sudo systemctl enable --now roshim.service
sudo systemctl status roshim.service --no-pager        # expect: active (running)
curl -sS http://127.0.0.1:8090/api/health | jq .       # expect: limits block
```

Logs: `journalctl -u roshim -f`

## 2. Add nginx location block

Open the existing site:

```bash
sudo -e /etc/nginx/sites-enabled/alexbottest.ru
```

Insert the contents of `nginx-roshim.conf` **inside** the `server { server_name alexbottest.ru; ... listen 443 ssl; ... }` block, next to `/kamelia/` and `/ozon/`. Do **not** add a second `server {}` — the existing one already has TLS.

Test and reload:

```bash
sudo nginx -t && sudo systemctl reload nginx
```

## 3. Verify

```bash
curl -sSI https://alexbottest.ru/roshim/ | head -5     # expect: HTTP/2 200
curl -sS  https://alexbottest.ru/roshim/api/health | jq .
```

Open **https://alexbottest.ru/roshim/** in a browser.

## Update flow

After pulling new code:

```bash
sudo systemctl restart roshim
```

For UI-only changes (HTML template edits): same command — FastAPI caches templates in memory, restart picks up new Jinja files.

## Rollback

```bash
sudo systemctl disable --now roshim.service
sudo rm /etc/systemd/system/roshim.service
sudo systemctl daemon-reload
# and remove the `location /roshim/ { ... }` block from nginx, reload
```

## Tuning the abuse guards

Edit `/etc/systemd/system/roshim.service` (Environment= lines) → `sudo systemctl daemon-reload && sudo systemctl restart roshim`. Defaults:

| Env | Default | Purpose |
|---|---|---|
| `ROSHIM_WEB_MAX_CONCURRENT` | 3 | parallel pipelines |
| `ROSHIM_WEB_MAX_BACKLOG` | 6 | total unfinished jobs before 429 |
| `ROSHIM_WEB_COST_CAP_USD` | 5.0 | hard stop on OpenRouter spend per process lifetime |
| `ROSHIM_WEB_JOB_TTL` | 1800 | seconds before finished jobs are evicted |
