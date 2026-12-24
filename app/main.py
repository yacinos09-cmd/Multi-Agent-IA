"""Deux applications ASGI indépendantes. Le jeton d'administration reste local."""

import os, sys, secrets, threading, subprocess, socket, time, webbrowser, traceback, zipfile, sqlite3
from pathlib import Path
from urllib.parse import urlsplit
from contextlib import closing
import httpx, uvicorn
from fastapi import FastAPI, Request, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
import channels, ingest, pages
from db import (
    APP,
    DATA,
    ROOT,
    DOC,
    Agent,
    Settings,
    agent,
    db,
    settings,
    save,
    protect,
    init,
    uid,
    pointer,
    event,
)
from engine import engine, status, port
from hardware import detect
from instance import Instance
from rag import answer

admin = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
admin.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "testserver"])
token = secrets.token_urlsafe(32)
stop = threading.Event()
secrets_list = ("secret", "verify", "token")


def spawn(fn, *args) -> None:
    threading.Thread(target=fn, args=args, daemon=True).start()


@admin.middleware("http")
async def check(req: Request, call_next):
    if req.url.path not in ["/", "/admin.js"] and not secrets.compare_digest(
        req.headers.get("x-admin", "").encode(), token.encode()
    ):
        return JSONResponse({"detail": "Session expirée"}, 403)
    try:
        r = await call_next(req)
    except Exception as e:
        event("admin", type(e).__name__)
        return JSONResponse(
            {"detail": str(e)[:180] if isinstance(e, ValueError) else type(e).__name__},
            400,
        )
    r.headers.update(
        {
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
        }
    )
    return r


@admin.get("/")
def home():
    return FileResponse(APP / "admin.html")


@admin.get("/admin.js")
def js():
    return FileResponse(APP / "admin.js", media_type="application/javascript")


@admin.get("/state")
def state():
    with db() as c:
        return dict(
            status=status,
            events=[
                dict(r)
                for r in c.execute("select * from events order by rowid desc limit 40")
            ],
            docs=[
                dict(r)
                for r in c.execute(
                    "select d.*, (select url from pages where doc_id=d.id) as url, (select count(*) from chunks where doc_id=d.id and agent_id=d.agent_id) as count from documents d"
                )
            ],
        )


@admin.get("/config")
def config():
    s = settings()
    opts = s.model_dump()
    for k in secrets_list:
        opts[k] = "••••••" if opts[k] else ""
    with db() as c:
        return dict(
            settings=opts,
            default=Agent(name="Nouvel agent").model_dump(),
            agents=[
                dict(
                    id=r["id"],
                    widget=r["widget"],
                    links=dict(
                        c.execute(
                            "select channel,token from links where agent_id=?",
                            (r["id"],),
                        ).fetchall()
                    ),
                    **Agent.model_validate_json(r["config"]).model_dump(),
                )
                for r in c.execute("select * from agents")
            ],
        )


def https(url: str, origin: bool = False) -> None:
    u = urlsplit(url)
    if (
        u.scheme != "https"
        or not u.hostname
        or u.username
        or u.password
        or u.query
        or u.fragment
        or (origin and u.path)
    ):
        raise ValueError("URL HTTPS invalide. Origine sans barre finale.")


@admin.post("/settings")
def update(s: Settings):
    old = settings()
    for k in secrets_list:
        if getattr(s, k) == "••••••":
            setattr(s, k, getattr(old, k))
    if s.chat_port in (s.port, port(s), port(s) + 1):
        raise ValueError(
            "Choisissez des ports différents pour le chat, le tunnel et le moteur"
        )
    https(s.graph)
    if s.public:
        https(s.public)
    if s.route:
        agent(s.route)
    if s.homepage:
        agent(s.homepage)
    if not Path(s.models).is_absolute() or not Path(s.data).is_absolute():
        raise ValueError("Chemin absolu requis")
    if s.data != str(DATA):
        dest = Path(s.data)
        if dest.exists() and any(dest.iterdir()):
            raise ValueError("Choisir un nouveau dossier vide")
        dest.mkdir(parents=True, exist_ok=True)
        pointer.write_text(s.data, encoding="utf8")
    elif pointer.exists() and DATA == ROOT / "data":
        pointer.unlink()
    if os.name == "nt":
        import winreg

        with winreg.CreateKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"
        ) as key:
            if s.autostart:
                winreg.SetValueEx(
                    key,
                    "StudioIA",
                    0,
                    winreg.REG_SZ,
                    f'"{sys.executable}" "{APP / "main.py"}" --background',
                )
            else:
                try:
                    winreg.DeleteValue(key, "StudioIA")
                except FileNotFoundError:
                    pass
    save(s)
    return "Enregistré. Relancer Studio pour appliquer les ports, dossiers et paramètres IA."


@admin.post("/agent")
def create(a: Agent, aid: str = ""):
    for origin in a.origins:
        https(origin, True)
    with db() as c:
        if aid:
            if not c.execute(
                "update agents set config=? where id=?", (a.model_dump_json(), aid)
            ).rowcount:
                raise ValueError("Agent absent")
        else:
            aid = uid()
            c.execute("insert into agents values(?,?,NULL)", (aid, a.model_dump_json()))
    return aid


@admin.delete("/agent/{aid}")
def remove(aid: str):
    s = settings()
    with db() as c:
        rows = c.execute("select * from documents where agent_id=?", (aid,)).fetchall()
        c.execute("delete from agents where id=?", (aid,))
    if aid in (s.route, s.homepage):
        if s.route == aid:
            s.route = ""
        if s.homepage == aid:
            s.homepage = ""
        save(s)
    for r in rows:
        ingest.path_for(r).unlink(missing_ok=True)


@admin.post("/key/{aid}")
def rotate(aid: str, revoke: bool = False):
    with db() as c:
        c.execute(
            "update agents set widget=? where id=?",
            (None if revoke else secrets.token_urlsafe(24), aid),
        )


@admin.post("/share/{aid}/{channel}")
def share(aid: str, channel: str, revoke: bool = False):
    agent(aid)
    if channel not in ("web", "wa"):
        raise ValueError("Canal inconnu")
    with db() as c:
        c.execute("delete from links where agent_id=? and channel=?", (aid, channel))
        if not revoke:
            c.execute(
                "insert into links values(?,?,?)",
                (aid, channel, secrets.token_urlsafe(24)),
            )


@admin.post("/page/{aid}")
def page(aid: str, body: dict):
    agent(aid)
    url = body.get("url", "").strip()
    label, text = pages.snapshot(url)
    did = uid()
    path = DOC / (did + ".txt")
    try:
        path.write_text(text, encoding="utf8")
        with db() as c:
            c.execute(
                "insert into documents(id,agent_id,name,ocr,state) values(?,?,?,0,'queued')",
                (did, aid, label + ".txt"),
            )
            c.execute("insert into pages values(?,?)", (did, url))
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return did


@admin.post("/upload/{aid}")
def upload(aid: str, file: UploadFile, ocr: bool = False):
    agent(aid)
    name = Path(file.filename or "").name[:220]
    ext = Path(name).suffix.lower()
    if ext not in (".pdf", ".txt", ".md", ".csv", ".docx"):
        raise ValueError("Format non pris en charge")
    did = uid()
    target = DOC / (did + ext)
    try:
        with target.open("xb") as f:
            while block := file.file.read(512 * 1024):
                if f.tell() + len(block) > 50 * 1024**2:
                    raise ValueError("Maximum 50 Mio")
                f.write(block)
        with db() as c:
            c.execute(
                "insert into documents(id,agent_id,name,ocr,state) values(?,?,?,?,'queued')",
                (did, aid, name, ocr),
            )
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return did


@admin.post("/doc/{aid}/{did}")
def doc(aid: str, did: str, delete: bool = False, ocr: bool = False):
    with db() as c:
        r = c.execute(
            "select * from documents where id=? and agent_id=?", (did, aid)
        ).fetchone()
        if not r:
            raise ValueError("Fichier absent")
        page_row = c.execute("select url from pages where doc_id=?", (did,)).fetchone()
        if page_row and not delete:
            _, text = pages.snapshot(page_row[0])
            if r["state"] == "running":
                raise ValueError("Indexation en cours")
            path = ingest.path_for(r)
            temp = path.with_suffix("." + uid() + ".tmp")
            temp.write_text(text, encoding="utf8")
            temp.replace(path)
        if delete:
            c.execute("delete from documents where id=? and agent_id=?", (did, aid))
        else:
            c.execute(
                "update documents set state='queued',ocr=?,error='' where id=? and agent_id=?",
                (ocr, did, aid),
            )
    if delete:
        ingest.path_for(r).unlink(missing_ok=True)


@admin.post("/ask/{aid}")
def ask(aid: str, data: dict):
    if not 0 < len(data["message"]) <= settings().limit:
        raise ValueError("Longueur invalide")
    return answer(aid, data["message"])


def backup() -> str:
    target = (
        DATA / "backups" / (time.strftime("%Y%m%d-%H%M%S") + "-" + uid()[:6] + ".zip")
    )
    tmp = target.with_suffix(".db")
    try:
        with db() as c, closing(sqlite3.connect(tmp)) as dest:
            c.backup(dest)
        with (
            zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z,
            closing(sqlite3.connect(tmp)) as c,
        ):
            z.write(tmp, "studio.db")
            c.row_factory = sqlite3.Row
            for row in c.execute("select * from documents"):
                path = ingest.path_for(row)
                z.write(path, "documents/" + path.name)
    finally:
        tmp.unlink(missing_ok=True)
    return str(target)


@admin.post("/action/{op}")
def action(op: str):
    s = settings()
    if op == "hardware":
        status["hardware"] = detect(s.models)
        return "Détection terminée"
    if op == "start":
        (ROOT / "configured").touch()
        spawn(engine.setup, s)
        return "Vérification lancée"
    if op == "pause":
        s.paused = not s.paused
        save(s)
        return "Indexation suspendue" if s.paused else "Indexation active"
    if op == "backup":
        return backup()
    if op == "meta":
        channels.graph(s)
        return "Connexion WhatsApp réussie"
    if op == "test":
        engine.embed("test", True)
        engine.request(
            0,
            dict(
                model=engine.model,
                messages=[{"role": "user", "content": "OK ?"}],
                max_tokens=8,
            ),
        )
        return "Les deux moteurs répondent"
    if op == "web":
        https(s.public)
        r = httpx.get(
            s.public.rstrip("/") + "/webhook",
            timeout=10,
            params={
                "hub.mode": "subscribe",
                "hub.challenge": "42",
                "hub.verify_token": s.verify,
            },
            trust_env=False,
        )
        if r.status_code != 200 or r.text != "42":
            raise ValueError("Vérifier le tunnel et le Verify Token")
        return "Webhook joignable"
    if op == "quit":
        stop.set()
        return "Arrêt en cours"
    raise HTTPException(404)


def window(link: str) -> None:
    for root in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        exe = Path(os.getenv(root, ".")) / "Microsoft/Edge/Application/msedge.exe"
        if exe.is_file():
            subprocess.Popen([str(exe), "--app=" + link])
            return
    webbrowser.open(link)


def run() -> None:
    if "--check" in sys.argv:
        init()
        assert protect(protect(b"ok"), True) == b"ok"
        print(detect(str(ROOT / "models")))
        return
    instance = Instance()
    try:
        if instance.start("--background" in sys.argv):
            serve(instance)
    finally:
        instance.close()


def serve(instance: Instance) -> None:
    init()
    s = settings()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    link = f"http://127.0.0.1:{sock.getsockname()[1]}/#{token}"

    def server(api, port):
        return uvicorn.Server(
            uvicorn.Config(
                api,
                host="127.0.0.1",
                port=port,
                access_log=False,
                proxy_headers=False,
                log_config=None,
                ws="none",
                loop="asyncio",
                http="h11",
            )
        )

    ui = server(admin, 0)
    web = server(channels.api, s.port)
    chat_server = server(channels.local, s.chat_port)
    servers = (chat_server, ui, web)

    def listen(listener, sockets):
        try:
            listener.run(sockets)
        finally:
            listener.stopped.set()

    for listener in servers:
        listener.stopped = threading.Event()
        spawn(listen, listener, [sock] if listener is ui else None)
    for _ in range(100):
        if ui.started and web.started and chat_server.started:
            break
        time.sleep(0.05)
    if not ui.started:
        raise RuntimeError("Administration inaccessible")
    if not chat_server.started:
        event("erreur", "Port de discussion locale indisponible")
    if not web.started:
        event("erreur", "Port public indisponible")
    if "--background" not in sys.argv:
        window(link)
    spawn(ingest.worker, stop)
    spawn(channels.worker, stop)
    if not (ROOT / "configured").exists():
        status.update(
            state="Choisir le dossier puis lancer l’installation",
            hardware=detect(s.models),
        )
    else:
        spawn(engine.setup, s)
    try:
        while not stop.wait(0.2):
            if instance.requested():
                try:
                    window(link)
                except OSError as exc:
                    event("fenêtre", type(exc).__name__)
    finally:
        ui.should_exit = web.should_exit = chat_server.should_exit = True
        engine.stop()
        # Laisser les écouteurs libérer leurs ports avant le prochain lancement.
        until = time.monotonic() + 3
        while not all(server.stopped.is_set() for server in servers) and time.monotonic() < until:
            time.sleep(0.05)


if __name__ == "__main__":
    try:
        run()
    except Exception:
        (ROOT / "startup.log").write_text(traceback.format_exc(), encoding="utf8")
        if os.name == "nt" and "--check" not in sys.argv:
            import ctypes

            ctypes.windll.user32.MessageBoxW(
                0, "Voir startup.log dans le dossier Studio", "Studio IA", 16
            )
        raise
