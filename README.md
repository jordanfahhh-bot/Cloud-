# Two-phone Android cloud platform (single VPS)
Browser -> Cloudflare Tunnel -> web -> agent -> phone1 / phone2. Needs x86_64, /dev/kvm, Docker.

Tunnel public hostname service: http://web:8000

In `agent/.env` set AGENT_TOKEN (32+ characters), TUNNEL_TOKEN, ADMIN_USER, ADMIN_PASSWORD, then:

    docker compose up -d --build

Limits: noVNC (not WebRTC), no pinch or audio, paste is one-way ASCII, no split APKs.
The agent holds the Docker socket (root-level access). Keep the token secret.

Test setup: run `bash start.sh` (login admin / 12).
