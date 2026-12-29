#!/usr/bin/env bash
# Pull the latest code from GitHub and restart (data is kept).
set -e
cd /opt/fittau && git pull --no-edit && ./venv/bin/pip install -r requirements.txt && sudo systemctl restart fittau && echo updated
