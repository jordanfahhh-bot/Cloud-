import asyncio, hmac, io, os, re, shlex, tarfile, zipfile
import docker, websockets
from fastapi import Depends, FastAPI, Header, HTTPException, UploadFile, WebSocket

TOKEN = os.environ["AGENT_TOKEN"]
assert len(TOKEN) >= 32, "AGENT_TOKEN needs 32+ characters"
def ok(h): return hmac.compare_digest((h or "").encode(), f"Bearer {TOKEN}".encode())
def auth(authorization: str = Header("")):
    if not ok(authorization): raise HTTPException(401)
app, dk = FastAPI(docs_url=None, openapi_url=None), docker.from_env()
PKG = re.compile(r"[A-Za-z]\w*(\.\w+)+")

def phone(pid):
    if pid not in (1, 2): raise HTTPException(404)
    return dk.containers.get(f"phone{pid}")

def adb(c, *args):
    r = c.exec_run(["timeout", "150", "adb", *args])
    return r.exit_code, r.output.decode(errors="replace").strip()

def must(c, *args):
    code, out = adb(c, *args)
    if code or "Failure" in out: raise HTTPException(400, out[-300:] or "ADB command failed")
    return out

@app.get("/devices", dependencies=[Depends(auth)])
def devices():
    out = []
    for i in (1, 2):
        c = phone(i); d = {"id": i, "status": "stopped"}; out.append(d)
        if c.status != "running": continue
        d["status"] = "booting"
        s = c.stats(stream=False)
        a, b = s["cpu_stats"], s["precpu_stats"]
        sys = a.get("system_cpu_usage", 0) - b.get("system_cpu_usage", 0)
        if sys > 0: d["cpu"] = f'{(a["cpu_usage"]["total_usage"] - b["cpu_usage"]["total_usage"]) / sys * 100:.0f}% of host'
        d["ram"] = f'{s["memory_stats"].get("usage", 0) / 2**30:.1f} GB'
        if adb(c, "shell", "getprop", "sys.boot_completed") == (0, "1"):
            d["status"] = "online"
            d["version"] = adb(c, "shell", "getprop", "ro.build.version.release")[1]
            f = adb(c, "shell", "df", "-h", "/data")[1].splitlines()[-1].split()
            d["storage"] = f"{f[2]} of {f[1]}"
    return out

@app.post("/devices/{pid}/power/{action}", dependencies=[Depends(auth)])
def power(pid: int, action: str):
    if action not in ("start", "stop", "restart"): raise HTTPException(404)
    getattr(phone(pid), action)(); return {"ok": True}

KEYS = {"back": "4", "home": "3", "recents": "187"}
@app.post("/devices/{pid}/input", dependencies=[Depends(auth)])
def send(pid: int, body: dict):
    c, k, v = phone(pid), body.get("type"), str(body.get("value", ""))
    if k == "key" and v in KEYS: must(c, "shell", "input", "keyevent", KEYS[v])
    elif k == "text" and v.isascii() and 0 < len(v) <= 500: must(c, "shell", "input", "text", shlex.quote(v.replace(" ", "%s")))
    elif k == "scroll": must(c, "shell", "input", "swipe", *(["500","1500","500","600"] if v == "down" else ["500","600","500","1500"]))
    elif k == "rotate": must(c, "emu", "rotate")
    else: raise HTTPException(400, "Unsupported input (text must be plain ASCII)")
    return {"ok": True}

@app.get("/devices/{pid}/apps", dependencies=[Depends(auth)])
def apps(pid: int):
    return sorted(l[8:] for l in must(phone(pid), "shell", "pm", "list", "packages", "-3").splitlines() if l.startswith("package:"))

@app.post("/devices/{pid}/apps", dependencies=[Depends(auth)])
def install(pid: int, file: UploadFile):
    data = file.file.read(95_000_001)
    try: valid = len(data) <= 95_000_000 and "AndroidManifest.xml" in zipfile.ZipFile(io.BytesIO(data)).namelist()
    except zipfile.BadZipFile: valid = False
    if not valid or not (file.filename or "").lower().endswith(".apk"): raise HTTPException(400, "Not a valid APK under 95 MB")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        info = tarfile.TarInfo("upload.apk"); info.size, info.mode = len(data), 0o644
        t.addfile(info, io.BytesIO(data))
    c = phone(pid); c.put_archive("/tmp", buf.getvalue())
    must(c, "install", "-r", "/tmp/upload.apk"); return {"ok": True}

@app.post("/devices/{pid}/apps/{pkg}/launch", dependencies=[Depends(auth)])
def launch(pid: int, pkg: str):
    if not PKG.fullmatch(pkg): raise HTTPException(400)
    must(phone(pid), "shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1"); return {"ok": True}

@app.delete("/devices/{pid}/apps/{pkg}", dependencies=[Depends(auth)])
def uninstall(pid: int, pkg: str):
    if not PKG.fullmatch(pkg): raise HTTPException(400)
    must(phone(pid), "uninstall", pkg); return {"ok": True}

@app.websocket("/ws/{pid}")
async def ws(sock: WebSocket, pid: int):
    if pid not in (1, 2) or not ok(sock.headers.get("authorization")): return await sock.close(1008)
    await sock.accept()
    async with websockets.connect(f"ws://phone{pid}:6080/websockify", max_size=None) as up:
        async def down():
            async for m in up: await sock.send_bytes(m)
        async def upward():
            while True: await up.send(await sock.receive_bytes())
        _, pending = await asyncio.wait([asyncio.create_task(down()), asyncio.create_task(upward())], return_when=asyncio.FIRST_COMPLETED)
        for t in pending: t.cancel()
