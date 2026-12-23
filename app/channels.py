"""Serveur exposable. Aucune route d'administration ici."""

import ipaddress
import hashlib, hmac, json, time, threading, collections
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import (
    FileResponse,
    PlainTextResponse,
    StreamingResponse,
    Response,
)
from starlette.concurrency import run_in_threadpool
import httpx
from db import APP, db, protect, settings, event, Agent, Settings
from rag import answer

api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
rates = {}
queue = threading.BoundedSemaphore(12)


async def raw(req: Request, limit: int) -> bytes:
    buf = bytearray()
    async for block in req.stream():
        if len(buf) + len(block) > limit:
            raise HTTPException(413)
        buf.extend(block)
    return bytes(buf)


@api.get("/widget.js")
def widget():
    return FileResponse(APP / "widget.js", media_type="application/javascript")


@api.get("/health")
def health():
    return {"studio": "online"}


def stream(result: dict):
    # Seuls les passages validés sont transmis en SSE.
    for i in range(0, len(result["text"]), 32):
        yield "data: " + json.dumps({"delta": result["text"][i : i + 32]}) + "\n\n"
    yield "data: " + json.dumps({"sources": result["sources"], "done": True}) + "\n\n"


@api.api_route("/chat/{key}", methods=["POST", "OPTIONS"])
async def chat(key: str, req: Request):
    s = settings()
    origin = req.headers.get("origin", "")
    with db() as c:
        r = c.execute("select id,config from agents where widget=?", (key,)).fetchone()
    if not s.cors or not origin or not r:
        raise HTTPException(403)
    a = Agent.model_validate_json(r["config"])
    if not a.active or origin not in a.origins:
        raise HTTPException(403)
    headers = {
        "Access-Control-Allow-Origin": origin,
        "Vary": "Origin",
        "Access-Control-Allow-Headers": "Content-Type",
        "Access-Control-Allow-Methods": "POST",
        "Cache-Control": "no-store",
        "X-Accel-Buffering": "no",
    }
    if req.method == "OPTIONS":
        return Response(status_code=204, headers=headers)
    now = time.monotonic()
    ip = req.client.host
    if s.proxy_ip and ip in ("127.0.0.1", "::1"):
        try:
            ip = str(ipaddress.ip_address(req.headers.get("x-real-ip", ip)))
        except ValueError:
            raise HTTPException(400)
    if len(rates) > 4096:
        for k in list(rates):
            if not rates[k] or rates[k][-1] < now - 60:
                del rates[k]
        if ip not in rates and len(rates) > 4096:
            raise HTTPException(429)
    bucket = rates.setdefault(ip, collections.deque())
    while bucket and bucket[0] < now - 60:
        bucket.popleft()
    if len(bucket) >= s.rpm:
        raise HTTPException(429, headers=headers)
    bucket.append(now)
    try:
        q = json.loads(await raw(req, 32768))["message"]
    except (ValueError, TypeError, KeyError):
        raise HTTPException(400, headers=headers)
    if not isinstance(q, str) or not 0 < len(q.strip()) <= s.limit:
        raise HTTPException(422, headers=headers)
    if not queue.acquire(False):
        raise HTTPException(503, headers=headers)
    try:
        result = await run_in_threadpool(answer, r["id"], q)
    except Exception as e:
        event("widget", type(e).__name__)
        raise HTTPException(503, headers=headers)
    finally:
        queue.release()
    return StreamingResponse(
        stream(result), headers=headers, media_type="text/event-stream"
    )


@api.get("/webhook")
def verify(req: Request):
    p = req.query_params
    s = settings()
    if (
        not s.verify
        or p.get("hub.mode") != "subscribe"
        or not hmac.compare_digest(
            p.get("hub.verify_token", "").encode(), s.verify.encode()
        )
    ):
        raise HTTPException(403)
    return PlainTextResponse(p.get("hub.challenge", ""))


@api.post("/webhook")
async def receive(req: Request):
    s = settings()
    data = await raw(req, 1024 * 1024)
    expected = "sha256=" + hmac.new(s.secret.encode(), data, hashlib.sha256).hexdigest()
    if not s.secret or not hmac.compare_digest(
        req.headers.get("x-hub-signature-256", "").encode(), expected.encode()
    ):
        raise HTTPException(403)
    count = 0
    try:
        with db() as c:
            for entry in json.loads(data)["entry"]:
                if not s.waba or entry["id"] != s.waba:
                    continue
                for change in entry["changes"]:
                    v = change["value"]
                    if (
                        not s.phone
                        or v.get("metadata", {}).get("phone_number_id") != s.phone
                    ):
                        continue
                    for msg in v.get("messages", []):
                        if msg.get("type") != "text" or not s.route:
                            continue
                        data = protect(
                            json.dumps(
                                [msg["from"], msg["text"]["body"], s.phone, s.waba]
                            ).encode()
                        )
                        count += c.execute(
                            "insert or ignore into messages(id,agent_id,payload,state) values(?,?,?,'queued')",
                            (msg["id"], s.route, data),
                        ).rowcount
    except (ValueError, TypeError, KeyError, AttributeError):
        raise HTTPException(400)
    event("webhook", f"{count} nouveau(x)")
    return {"ok": True}


def graph(s: Settings, payload: dict | None = None) -> None:
    if not s.token or not s.phone or not s.graph.startswith("https://"):
        raise ValueError("Paramètres WhatsApp incomplets")
    url = s.graph.rstrip("/") + "/" + s.phone
    headers = {"Authorization": "Bearer " + s.token}
    with httpx.Client(timeout=20, trust_env=False) as c:
        r = (
            c.post(url + "/messages", headers=headers, json=payload)
            if payload
            else c.get(url, headers=headers)
        )
        r.raise_for_status()


def dispatch() -> bool:
    with db() as c:
        r = c.execute(
            "update messages set state='running' where id=(select id from messages where state='queued' order by rowid limit 1) returning *"
        ).fetchone()
    if not r:
        return False
    state = "error"
    try:
        to, q, phone, waba = json.loads(protect(r["payload"], True))
        s = settings()
        if (phone, waba, r["agent_id"]) != (s.phone, s.waba, s.route) or not s.route:
            raise ValueError("Routage modifié")
        if len(q) > s.limit:
            body = "Message trop long."
        else:
            try:
                body = answer(s.route, q)["text"]
            except (TimeoutError, httpx.TimeoutException, RuntimeError):
                body = "Service temporairement indisponible. Merci de réessayer."
        # Aucun nouvel envoi automatique après une issue réseau ambiguë.
        with db() as c:
            c.execute("update messages set state='sending' where id=?", (r["id"],))
        state = "uncertain"
        graph(
            s,
            dict(
                messaging_product="whatsapp",
                to=to,
                type="text",
                text={"body": body[:4096], "preview_url": False},
            ),
        )
        state = "sent"
    except Exception as e:
        event("whatsapp", type(e).__name__)
    finally:
        with db() as c:
            c.execute(
                "update messages set state=?,payload=NULL where id=?", (state, r["id"])
            )
        event("livraison", state)
    return True


def worker(stop: threading.Event) -> None:
    last = 0
    while not stop.wait(0.5):
        try:
            if time.time() - last > 3600:
                with db() as c:
                    c.execute(
                        "delete from events where ts<unixepoch()-?",
                        (settings().retention * 86400,),
                    )
                last = time.time()
            dispatch()
        except Exception as e:
            event("file", type(e).__name__)
