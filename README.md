# Two-phone Android cloud platform
Browser -> Railway (login, dashboard) -> Cloudflare Tunnel -> agent on your KVM VPS -> phone1 / phone2.
Railway has no /dev/kvm, privileged containers or nested virtualization, so no Android runs there.

## 1. VPS (x86_64 with KVM; needs Docker and the compose plugin)
Create a Cloudflare Tunnel with public hostname -> http://agent:9000, copy its token, then in `agent/`:

    echo "AGENT_TOKEN=$(openssl rand -hex 32)" > .env
    echo "TUNNEL_TOKEN=<tunnel token>" >> .env
    docker compose up -d --build

First boot takes several minutes. No phone or ADB port is published.

## 2. Railway
Deploy the repository root, attach a Volume at /data, generate a domain, and set:

| Variable | Value |
|---|---|
| ADMIN_USER, ADMIN_PASSWORD | your login (use a long password) |
| AGENT_URL | https:// tunnel hostname |
| AGENT_TOKEN | same as the VPS .env |
| SESSION_SECRET | optional; otherwise generated in DATA_DIR |
| DATA_DIR | optional, default /data |
| PORT | set by Railway |

## 3. Check it works
- Both cards reach "online".
- Install an APK on Phone 01; it must not appear on Phone 02.
- Restart Phone 01; the app must still be there.

## Limits
- Screen is VNC (noVNC), not WebRTC: expect some lag. No pinch gestures or audio.
- Paste is one-way (into Android) and ASCII only. Split APKs are not supported.
- The agent holds the Docker socket, which is root-level access to the VPS. Keep the token secret.
