#!/usr/bin/env bash
# FITTAU - one-shot setup on a fresh Ubuntu 22.04/24.04 Lightsail instance.
# Usage:  bash setup.sh <git-clone-url>
set -euo pipefail
REPO_URL="${1:?usage: bash setup.sh <git-clone-url>}"
APP_DIR=/opt/fittau
DB_NAME=fittau
DB_USER=fittau
DB_PASS="$(openssl rand -hex 12)"
SECRET="$(openssl rand -hex 24)"

sudo apt-get update -y
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv python3-pip nginx mysql-server git

# --- app code
sudo rm -rf "$APP_DIR"
sudo git clone "$REPO_URL" "$APP_DIR"
sudo chown -R "$USER":"$USER" "$APP_DIR"
cd "$APP_DIR"
python3 -m venv venv
./venv/bin/pip install -r requirements.txt

# --- database (schema + seed run as MySQL root via socket)
sudo systemctl enable --now mysql
sudo mysql -e "DROP DATABASE IF EXISTS ${DB_NAME};"
sudo mysql < sql/table_creation.sql
sudo mysql < sql/data_insert.sql
sudo mysql -e "CREATE USER IF NOT EXISTS '${DB_USER}'@'localhost' IDENTIFIED BY '${DB_PASS}'; ALTER USER '${DB_USER}'@'localhost' IDENTIFIED BY '${DB_PASS}'; GRANT ALL ON ${DB_NAME}.* TO '${DB_USER}'@'localhost'; FLUSH PRIVILEGES;"

# --- gunicorn service
sudo tee /etc/systemd/system/fittau.service >/dev/null <<UNIT
[Unit]
Description=FITTAU Flask app
After=network.target mysql.service

[Service]
User=$USER
WorkingDirectory=$APP_DIR
Environment=DB_HOST=127.0.0.1
Environment=DB_USER=${DB_USER}
Environment=DB_PASSWORD=${DB_PASS}
Environment=DB_NAME=${DB_NAME}
Environment=SECRET_KEY=${SECRET}
ExecStart=$APP_DIR/venv/bin/gunicorn --workers 2 --bind 127.0.0.1:8000 wsgi:application
Restart=always

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now fittau
sudo systemctl restart fittau

# --- nginx reverse proxy on port 80
sudo tee /etc/nginx/sites-available/fittau >/dev/null <<'NGINX'
server {
    listen 80 default_server;
    server_name _;
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
NGINX
sudo ln -sf /etc/nginx/sites-available/fittau /etc/nginx/sites-enabled/fittau
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl restart nginx

echo "DONE. Open http://$(curl -s ifconfig.me) in a browser."
