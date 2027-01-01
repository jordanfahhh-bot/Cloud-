#!/bin/bash
# TEST ONLY: login is admin / 12
set -e
cd "$(dirname "$0")/agent"
touch .env; chmod 600 .env
grep -q '^AGENT_TOKEN=' .env || echo "AGENT_TOKEN=$(openssl rand -hex 32)" >> .env
grep -q '^TUNNEL_TOKEN=' .env || { read -p "Tunnel token: " T; echo "TUNNEL_TOKEN=$T" >> .env; }
sed -i '/^ADMIN_/d' .env
printf 'ADMIN_USER=admin\nADMIN_PASSWORD=12\n' >> .env
sudo docker compose up -d --build
