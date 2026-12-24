"""Serveur exposable. Aucune route d'administration ici."""

import ipaddress, asyncio, secrets
from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
import hashlib, hmac, json, time, threading, collections
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import (
    FileResponse,
    PlainTextResponse,
    StreamingResponse,
    Response,
)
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


local = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
local.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@api.get("/")
@api.get("/chat")
@local.get("/chat")
def chat_page():
    return FileResponse(
        APP / "chat.html",
        headers={
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
        },
    )


@api.get("/chat.js")
@local.get("/chat.js")
def chat_script():
    return FileResponse(APP / "chat.js", media_type="application/javascript")


def available(req: Request) -> list[dict]:
    if req.headers.get("x-studio") != "chat":
        raise HTTPException(403)
    with db() as c:
        if req.app is local:
            rows = c.execute("select id,config from agents")
        elif not req.headers.get("x-link"):
            # Seul cet agent est consultable sans lien. La même règle protège /talk.
            rows = c.execute("select id,config from agents where id=?", (settings().homepage,))
        else:
            rows = c.execute(
                "select id,config from agents join links on agent_id=id where channel='web' and token=?",
                (req.headers.get("x-link", ""),),
            )
        return [
            dict(
                id=r["id"],
                name=a.name,
                domain=a.domain,
                welcome=a.welcome,
                suggestions=a.suggestions,
                memory=a.memory,
            )
            for r in rows
            if (a := Agent.model_validate_json(r["config"])).active
        ]


@api.get("/directory")
@local.get("/directory")
def directory(req: Request):
    return JSONResponse(available(req), headers={"Cache-Control": "no-store"})


@api.post("/talk/{aid}")
@local.post("/talk/{aid}")
async def talk(aid: str, req: Request):
    if not any(a["id"] == aid for a in available(req)):
        raise HTTPException(403)
    return await respond(
        req, aid, settings(), {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    )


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
    return await respond(req, r["id"], s, headers)


async def respond(req: Request, aid: str, s: Settings, headers: dict):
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
        data = json.loads(await raw(req, 32768))
        q = data["message"]
        history = data.get("history", [])
        if not isinstance(history, list) or any(
            not isinstance(turn, str) for turn in history
        ):
            raise HTTPException(422)
    except (ValueError, TypeError, KeyError):
        raise HTTPException(400, headers=headers)
    if not isinstance(q, str) or not 0 < len(q.strip()) <= s.limit:
        raise HTTPException(422, headers=headers)
    if not queue.acquire(False):
        raise HTTPException(503, headers=headers)
    # Le worker conserve sa place jusqu'à la fin du calcul même après déconnexion.
    ref = secrets.token_hex(4)
    started = time.monotonic()
    stage = ["En attente du moteur"]

    def progress(label: str):
        stage[0] = label

    def work():
        try:
            return answer(aid, q, history, progress=progress), None
        except Exception as exc:
            detail = type(exc).__name__
            if isinstance(exc, httpx.TimeoutException):
                reason = "Le calcul a dépassé le délai du moteur local."
            elif isinstance(exc, TimeoutError):
                reason = "Le moteur traite déjà d’autres questions. Réessayez dans un instant."
            elif isinstance(exc, httpx.HTTPStatusError):
                detail += " HTTP " + str(exc.response.status_code)
                reason = "Le moteur local a refusé la requête. Essayez une nouvelle discussion plus courte."
            elif isinstance(exc, httpx.ConnectError):
                reason = "Le serveur IA local ne répond plus. Vérifiez le moteur dans Studio IA."
            elif isinstance(exc, RuntimeError) and str(exc)=="Moteur indisponible":
                reason = "Le modèle n’est pas prêt. Vérifiez son chargement dans Studio IA."
            else:
                reason = "Le traitement de la question a échoué."
            event("diagnostic IA", f"{ref} · {stage[0]} · {detail} · {int(time.monotonic()-started)} s")
            return None, f"{reason} Réf. {ref}"
        finally:
            queue.release()

    try:
        job = asyncio.get_running_loop().run_in_executor(None,work)
    except Exception:
        queue.release()
        raise
    return StreamingResponse(
        follow(job,stage,started), headers={**headers,"Cache-Control":"no-cache, no-store, no-transform"},
        media_type="text/event-stream"
    )


async def follow(job,stage:list[str],started:float,interval:float=5.0):
    # Le premier événement part sans attendre l'inférence. Seul le texte validé est ensuite envoyé.
    yield 'data: {"status":"Question reçue","elapsed":0}\n\n'
    while not job.done():
        finished,_ = await asyncio.wait([job],timeout=interval)
        if not finished:
            yield "data: "+json.dumps({"status":stage[0],"elapsed":int(time.monotonic()-started)})+"\n\n"
    result,error=job.result()
    if error:
        yield "data: "+json.dumps({"error":error,"done":True})+"\n\n"
        return
    for frame in stream(result):
        yield frame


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
                        if msg.get("type") != "text":
                            continue
                        mid = msg["id"]
                        # Verrou d'écriture avant le routage. Un doublon ne peut pas changer la session.
                        if not c.execute(
                            "insert or ignore into messages(id,state) values(?,'queued')",
                            (mid,),
                        ).rowcount:
                            continue
                        sender = msg["from"]
                        q = msg["text"]["body"].strip()
                        peer = hashlib.sha256(
                            (s.waba + ":" + s.phone + ":" + sender).encode()
                        ).hexdigest()
                        route = s.route
                        code = ""
                        if q.casefold().startswith("agent:"):
                            code = q[6:].strip()
                            link = c.execute(
                                "select agent_id from links where channel='wa' and token=?",
                                (code,),
                            ).fetchone()
                            if not link:
                                c.execute(
                                    "update messages set state='invalid' where id=?",
                                    (mid,),
                                )
                                continue
                            c.execute(
                                "replace into wa_sessions(peer,token,ts) values(?,?,unixepoch())",
                                (peer, code),
                            )
                            route = link[0]
                            q = "Bonjour"
                        elif q.casefold() == "/reset":
                            c.execute("delete from wa_sessions where peer=?", (peer,))
                            q = "Bonjour"
                        else:
                            link = c.execute(
                                "select agent_id,l.token from links l join wa_sessions w on w.token=l.token where peer=? and w.ts>unixepoch()-86400 and channel='wa'",
                                (peer,),
                            ).fetchone()
                            if link:
                                route, code = link
                                c.execute(
                                    "update wa_sessions set ts=unixepoch() where peer=?",
                                    (peer,),
                                )
                        if not route:
                            c.execute(
                                "update messages set state='unassigned' where id=?",
                                (mid,),
                            )
                            continue
                        payload = protect(
                            json.dumps(
                                [sender, q, s.phone, s.waba, peer, code]
                            ).encode()
                        )
                        c.execute(
                            "update messages set agent_id=?,payload=? where id=?",
                            (route, payload, mid),
                        )
                        count += 1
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
        to, q, phone, waba, *extra = json.loads(protect(r["payload"], True))
        s = settings()
        peer, code = extra or ("", "")
        aid = r["agent_id"]
        history = []
        if (phone, waba) != (s.phone, s.waba) or not aid:
            raise ValueError("Routage modifié")
        if code:
            with db() as c:
                row = c.execute(
                    "select w.context from wa_sessions w join links l on w.token=l.token where w.peer=? and w.token=? and l.agent_id=? and l.channel='wa'",
                    (peer, code, aid),
                ).fetchone()
                if not row:
                    raise ValueError("Session remplacée")
                if row[0]:
                    history = json.loads(protect(row[0], True))
        elif aid != s.route:
            raise ValueError("Routage modifié")
        if len(q) > s.limit:
            body = "Message trop long."
        else:
            try:
                body = answer(aid, q, history)["text"]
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
        if code:
            from db import agent

            memory = agent(aid).memory
            context = (
                protect(
                    json.dumps(
                        (history + [q[:400], body[:500]])[-2 * memory :]
                    ).encode()
                )
                if memory
                else None
            )
            with db() as c:
                c.execute(
                    "update wa_sessions set context=? where peer=? and token=?",
                    (context, peer, code),
                )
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
                    c.execute("delete from wa_sessions where ts<unixepoch()-86400")
                last = time.time()
            dispatch()
        except Exception as e:
            event("file", type(e).__name__)
