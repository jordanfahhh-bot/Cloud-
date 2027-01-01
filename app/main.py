import asyncio, hmac, os, pathlib, secrets, time
from urllib.parse import urlparse
import httpx, websockets
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket
from fastapi.responses import FileResponse
from itsdangerous import BadSignature, TimestampSigner

USER, PASSWORD = os.environ["ADMIN_USER"], os.environ["ADMIN_PASSWORD"]
AGENT, TOKEN = os.environ["AGENT_URL"].rstrip("/"), os.environ["AGENT_TOKEN"]
assert AGENT.startswith(("https://", "http://agent:")), "AGENT_URL must be https or the internal agent"

def secret():
    if s := os.getenv("SESSION_SECRET"): return s
    p = pathlib.Path(os.getenv("DATA_DIR", "/data")); p.mkdir(parents=True, exist_ok=True)
    f = p / "session.key"
    if not f.exists(): f.write_text(secrets.token_hex(32))
    return f.read_text()

signer, app, fails = TimestampSigner(secret()), FastAPI(docs_url=None, openapi_url=None), []
AUTH = {"Authorization": f"Bearer {TOKEN}"}

def authed(conn):
    try: return signer.unsign(conn.cookies.get("s", ""), max_age=43200) == b"admin"
    except BadSignature: return False

def same_origin(conn):
    return urlparse(conn.headers.get("origin", "")).netloc == conn.headers.get("host")

@app.get("/health")
def health(): return {"ok": True}

@app.get("/")
def index(): return FileResponse(pathlib.Path(__file__).parent / "static/index.html")

@app.post("/login")
async def login(req: Request, res: Response):
    fails[:] = [t for t in fails if time.time() - t < 300]
    if len(fails) >= 10: raise HTTPException(429, "Too many attempts. Wait 5 minutes.")
    d = await req.json()
    ok = hmac.compare_digest(str(d.get("u")).encode(), USER.encode()) & hmac.compare_digest(str(d.get("p")).encode(), PASSWORD.encode())
    if not ok:
        fails.append(time.time()); raise HTTPException(401, "Wrong username or password")
    res.set_cookie("s", signer.sign("admin").decode(), httponly=True, secure=True, samesite="strict", max_age=43200)
    return {"ok": True}

@app.post("/logout")
def logout(res: Response):
    res.delete_cookie("s"); return {"ok": True}

@app.api_route("/api/{path:path}", methods=["GET", "POST", "DELETE"])
async def proxy(path: str, req: Request):
    if not authed(req): raise HTTPException(401, "Sign in")
    if req.method != "GET" and not same_origin(req): raise HTTPException(403)
    if int(req.headers.get("content-length", 0)) > 96_000_000: raise HTTPException(413, "APK too large")
    h = AUTH | {"content-type": req.headers.get("content-type", "application/json")}
    try:
        async with httpx.AsyncClient(timeout=180) as c:
            r = await c.request(req.method, f"{AGENT}/{path}", content=await req.body(), headers=h)
    except httpx.HTTPError: raise HTTPException(502, "Android host unreachable")
    return Response(r.content, r.status_code, media_type=r.headers.get("content-type"))

@app.websocket("/ws/{pid}")
async def ws(sock: WebSocket, pid: int):
    if pid not in (1, 2) or not authed(sock) or not same_origin(sock):
        return await sock.close(1008)
    await sock.accept()
    url = AGENT.replace("http", "ws", 1) + f"/ws/{pid}"
    async with websockets.connect(url, additional_headers=AUTH, max_size=None) as up:
        async def down():
            async for m in up: await sock.send_bytes(m)
        async def upward():
            while True: await up.send(await sock.receive_bytes())
        _, pending = await asyncio.wait([asyncio.create_task(down()), asyncio.create_task(upward())], return_when=asyncio.FIRST_COMPLETED)
        for t in pending: t.cancel()
