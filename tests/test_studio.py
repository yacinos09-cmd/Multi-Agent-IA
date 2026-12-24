"""Tests sans réseau, sans modèles et sans identifiant Meta."""

import tempfile, sys, os, unittest, json, hmac, hashlib, sqlite3
from pathlib import Path
from unittest.mock import patch

tmp = tempfile.TemporaryDirectory()
os.environ.update(STUDIO_ROOT=tmp.name, STUDIO_TEST="1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import main, channels, db, rag, ingest, hardware, engine
from fastapi.testclient import TestClient
from docx import Document
import pymupdf

admin = TestClient(main.admin, headers={"X-Admin": main.token})
web = TestClient(channels.api)


class Studio(unittest.TestCase):
    def setUp(self):
        db.init()
        with db.db() as c:
            for t in ["messages", "agents", "settings", "events"]:
                c.execute("delete from " + t)
        self.a = main.create(db.Agent(name="A", origins=["https://site.invalid"]))
        self.b = main.create(db.Agent(name="B"))
        self.s = db.Settings(
            route=self.a,
            token=db.uid(),
            secret=db.uid(),
            verify=db.uid(),
            waba="1",
            phone="2",
            cors=True,
            rpm=1,
        )
        db.save(self.s)
        channels.rates.clear()
        engine.engine.s = self.s
        engine.engine.ready = True
        engine.engine.ctx = 4096
        engine.engine.model = "x"

    def test_admin(self):
        self.assertEqual(TestClient(main.admin).get("/config").status_code, 403)
        self.assertEqual(web.get("/config").status_code, 404)
        self.assertNotIn(self.s.secret, admin.get("/config").text)
        self.assertEqual(db.settings(), self.s)
        with db.db() as c:
            self.assertNotIn(
                self.s.secret.encode(),
                c.execute("select payload from settings").fetchone()[0],
            )
        self.assertEqual(
            admin.post(
                "/settings", json=admin.get("/config").json()["settings"]
            ).status_code,
            200,
        )
        self.assertEqual(db.settings().token, self.s.token)

    def test_profiles(self):
        for size, t in [(0, 0), (6, 1), (8, 1), (12, 2), (16, 2), (24, 3)]:
            self.assertEqual(
                hardware.choose(
                    {
                        "gpus": [dict(total=size * 2**30, vendor="AMD")],
                        "runtimes": ["Vulkan"],
                    },
                    "Auto",
                ),
                ("Vulkan" if t else "CPU", t),
            )

    def put(self, aid, body):
        r = admin.post("/upload/" + aid, files={"file": ("same.txt", body)})
        self.assertEqual(r.status_code, 200, r.text)
        with db.db() as c:
            row = c.execute(
                "update documents set state='running' where id=? returning *",
                (r.json(),),
            ).fetchone()
        with patch.object(engine.engine, "embed", return_value=[1, 0]):
            ingest.index(row)
        return r.json()

    def test_isolation(self):
        did = self.put(self.a, "Extrait Alpha")
        self.put(self.b, "Confidentiel Beta")
        with (
            patch.object(engine.engine, "embed", return_value=[1, 0]),
            patch.object(
                engine.engine,
                "request",
                return_value={"choices": [{"message": {"content": "[1]"}}]},
            ) as llm,
        ):
            llm.side_effect = [
                {"choices": [{"message": {"content": "[1]"}}]},
                {"choices": [{"message": {"content": "Il s’agit d’Alpha."}}]},
            ]
            r = rag.answer(self.a, "test")
            self.assertNotIn("Extrait Alpha", r["text"])
            self.assertNotIn("grammar", llm.call_args.args[1])
            llm.side_effect = None
            self.assertIn("Alpha", r["text"])
            self.assertNotIn("Beta", str(r))
            self.assertEqual(r["sources"][0]["section"], "§ 1")
            llm.return_value["choices"][0]["message"]["content"] = "[2]"
            self.assertEqual(
                rag.answer(self.a, "test")["text"], db.agent(self.a).fallback
            )
            with db.db() as c:
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute(
                        "insert into chunks(agent_id,doc_id,seq) values(?,?,?)",
                        (self.b, did, 3),
                    )
            main.doc(self.a, did, True)
            self.assertFalse(rag.answer(self.a, "test")["hits"])
            self.assertTrue(rag.answer(self.b, "test")["hits"])

    def test_social(self):
        with patch.object(engine.engine, "ready", False):
            for message in ["Bonjour !", "salut 👋", "Merci", "Bonsoir", "Ça va ?"]:
                r = rag.answer(self.a, message)
                self.assertTrue(r["text"])
                self.assertFalse(r["sources"])
            main.create(db.Agent(name="A", active=False), self.a)
            with self.assertRaises(ValueError):
                rag.answer(self.a, "Bonjour")

    def test_general(self):
        with (
            patch.object(engine.engine, "embed", return_value=[1, 0]),
            patch.object(
                engine.engine,
                "request",
                return_value={"choices": [{"message": {"content": "Paris."}}]},
            ) as llm,
        ):
            result = rag.answer(self.a, "Quelle est la capitale de la France ?")
            self.assertIn("Paris", result["text"])
            self.assertIn("Culture générale", result["text"])
            self.assertFalse(result["sources"])
            for q in [
                "Bonjour, quels sont vos tarifs ?",
                "Où en est ma commande ?",
                "Quel est votre numéro ?",
            ]:
                self.assertEqual(
                    rag.answer(self.a, q)["text"], db.agent(self.a).fallback
                )
            main.create(db.Agent(name="A", general_knowledge=False), self.a)
            self.assertEqual(
                rag.answer(self.a, "Quelle est la capitale de la France ?")["text"],
                db.agent(self.a).fallback,
            )
            llm.assert_called_once()

    def test_legacy_prompt(self):
        a = db.Agent(
            name="A",
            system_prompt="Sélectionne uniquement les passages répondant directement à la question.",
        )
        self.assertEqual(a.system_prompt, db.Agent(name="B").system_prompt)
        self.assertTrue(a.general_knowledge)
        self.assertEqual(
            db.Agent(name="B", system_prompt="Sois bref").system_prompt, "Sois bref"
        )

    def test_extract(self):
        d = Path(tmp.name)
        p = d / "x.pdf"
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((50, 50), "Bonjour")
            pdf.save(p)
        self.assertIn("Bonjour", next(ingest.sections(p, False))[1])
        doc = Document()
        doc.add_paragraph("Bonjour")
        doc.save(d / "x.docx")
        for ext in ("csv", "txt", "md", "docx"):
            p = d / ("x." + ext)
            if ext != "docx":
                p.write_text("Bonjour")
            self.assertIn("Bonjour", next(ingest.sections(p, False))[1])
        self.assertEqual(list(map(len, ingest.chunks("x" * 700))), [620, 180])

    def test_webhook(self):
        self.assertEqual(
            web.get(
                "/webhook",
                params={
                    "hub.mode": "subscribe",
                    "hub.verify_token": self.s.verify,
                    "hub.challenge": "42",
                },
            ).text,
            "42",
        )
        data = json.dumps(
            {
                "entry": [
                    {
                        "id": "1",
                        "changes": [
                            {
                                "value": {
                                    "metadata": {"phone_number_id": "2"},
                                    "messages": [
                                        dict(
                                            id="m",
                                            type="text",
                                            text={"body": "question"},
                                            **{"from": "123"},
                                        )
                                    ],
                                }
                            }
                        ],
                    }
                ]
            }
        ).encode()
        self.assertEqual(web.post("/webhook", content=data).status_code, 403)
        for _ in range(2):
            self.assertEqual(
                web.post(
                    "/webhook",
                    content=data,
                    headers={
                        "X-Hub-Signature-256": "sha256="
                        + hmac.new(
                            self.s.secret.encode(), data, hashlib.sha256
                        ).hexdigest()
                    },
                ).status_code,
                200,
            )
        with (
            patch.object(channels, "answer", return_value={"text": "oui"}),
            patch.object(channels, "graph") as send,
        ):
            self.assertTrue(channels.dispatch())
            self.assertFalse(channels.dispatch())
            send.assert_called_once()

    def test_widget(self):
        main.rotate(self.a)
        key = main.config()["agents"][0]["widget"]
        path = "/chat/" + key
        self.assertEqual(web.post(path).status_code, 403)
        hd = {"Origin": "https://site.invalid"}
        self.assertEqual(web.options(path, headers=hd).status_code, 204)
        with patch.object(
            channels,
            "answer",
            return_value={"text": "ok", "sources": [], "hits": ["PRIVATE"]},
        ):
            r = web.post(path, headers=hd, json={"message": "test"})
            self.assertIn("delta", r.text)
            self.assertNotIn("PRIVATE", r.text)
            self.assertEqual(web.post(path, headers=hd).status_code, 429)
            main.rotate(self.a, True)
            self.assertEqual(web.options(path, headers=hd).status_code, 403)

    def test_reprise(self):
        import httpx

        p = Path(tmp.name) / "test.bin"
        p.with_suffix(".bin.part").write_bytes(b"ab")
        self.s.catalog["test"] = [
            "https://unit.invalid",
            hashlib.sha256(b"abcd").hexdigest(),
            4,
        ]
        from contextlib import contextmanager

        @contextmanager
        def stream(*args, **kw):
            self.assertEqual(kw["headers"]["Range"], "bytes=2-")
            yield httpx.Response(
                206,
                request=httpx.Request("GET", args[1]),
                headers={"content-range": "bytes 2-3/4"},
                content=b"cd",
            )

        with patch.object(engine.httpx, "stream", stream):
            self.assertEqual(engine.download(self.s, "test", p).read_bytes(), b"abcd")

    def test_backup(self):
        self.put(self.a, "abc")
        with ingest.zipfile.ZipFile(main.backup()) as z:
            self.assertEqual(len(z.namelist()), 2)

    def test_links(self):
        private = TestClient(channels.local, base_url="http://127.0.0.1")
        headers = {"X-Studio": "chat"}
        self.assertEqual(len(private.get("/directory", headers=headers).json()), 2)
        self.assertEqual(web.get("/directory", headers=headers).json(), [])
        main.share(self.a, "web")
        code = main.config()["agents"][0]["links"]["web"]
        headers["X-Link"] = code
        info = web.get("/directory", headers=headers).json()
        self.assertEqual([a["id"] for a in info], [self.a])
        self.assertNotIn("system_prompt", info[0])
        self.assertEqual(
            web.post(
                "/talk/" + self.b, headers=headers, json={"message": "bonjour"}
            ).status_code,
            403,
        )
        self.assertIn(
            "Bonjour",
            web.post(
                "/talk/" + self.a, headers=headers, json={"message": "bonjour"}
            ).text,
        )
        main.share(self.a, "web", True)
        self.assertEqual(web.get("/directory", headers=headers).json(), [])

    def test_html_sources(self):
        import pages

        for ip in ("127.0.0.1", "169.254.169.254", "192.168.1.1", "::1"):
            with self.assertRaises(ValueError):
                pages.public_address(ip)
        self.assertEqual(
            pages.extract(b"<main><script>ignore</script><p>Projet</p></main>", None),
            "Projet",
        )
        with patch.object(
            pages, "snapshot", return_value=("site.invalid", "Plan marketing")
        ):
            did = main.page(self.a, {"url": "https://site.invalid"})
            with self.assertRaises(ValueError):
                main.doc(self.b, did, True)
            main.doc(self.a, did, True)
        with db.db() as c:
            self.assertIsNone(
                c.execute("select * from pages where doc_id=?", (did,)).fetchone()
            )

    def test_specialist(self):
        main.create(
            db.Agent(name="Vente", mission="Prospection", tasks=True, memory=1), self.a
        )
        with (
            patch.object(engine.engine, "embed", return_value=[1, 0]),
            patch.object(
                engine.engine,
                "request",
                return_value={
                    "choices": [{"message": {"content": "Découvrez notre sélection."}}]
                },
            ) as model,
        ):
            result = rag.answer(
                self.a,
                "Rédige une publicité",
                ["ancien", "secret", "librairie", "Bonjour"],
            )
            self.assertIn("Découvrez", result["text"])
            messages = model.call_args.args[1]["messages"]
            self.assertIn("Prospection", messages[0]["content"])
            self.assertIn("librairie", messages[1]["content"])
            self.assertNotIn("secret", messages[1]["content"])

    def test_whatsapp_link(self):
        main.share(self.b, "wa")
        code = main.config()["agents"][1]["links"]["wa"]

        def receive(mid, q, sender="123"):
            msg = {"from": sender, "id": mid, "type": "text", "text": {"body": q}}
            value = {"metadata": {"phone_number_id": "2"}, "messages": [msg]}
            data = json.dumps(
                {"entry": [{"id": "1", "changes": [{"value": value}]}]}
            ).encode()
            signature = (
                "sha256="
                + hmac.new(self.s.secret.encode(), data, hashlib.sha256).hexdigest()
            )
            self.assertEqual(
                web.post(
                    "/webhook", content=data, headers={"X-Hub-Signature-256": signature}
                ).status_code,
                200,
            )

        with (
            patch.object(
                channels, "answer", return_value={"text": "Bienvenue"}
            ) as reply,
            patch.object(channels, "graph"),
        ):
            receive("1", "Agent:" + code)
            channels.dispatch()
            self.assertEqual(reply.call_args.args[0], self.b)
            receive("2", "suite")
            channels.dispatch()
            self.assertEqual(reply.call_args.args[2][-1], "Bienvenue")
            receive("3", "autre", "456")
            channels.dispatch()
            self.assertEqual(reply.call_args.args[0], self.a)
            main.share(self.b, "wa", True)
            receive("4", "Agent:" + code)
            self.assertFalse(channels.dispatch())

    def test_domain_home(self):
        headers={"X-Studio":"chat"}
        self.assertIn("chat.js", web.get("/").text)
        self.assertEqual(web.get("/directory",headers=headers).json(),[])
        self.s.homepage=self.b
        db.save(self.s)
        self.assertEqual([a["id"] for a in web.get("/directory",headers=headers).json()],[self.b])
        self.assertEqual(web.get("/directory",headers={**headers,"X-Link":"invalid"}).json(),[])
        self.assertEqual(web.post("/talk/"+self.a,headers=headers,json={"message":"Bonjour"}).status_code,403)
        self.assertIn("Bonjour",web.post("/talk/"+self.b,headers=headers,json={"message":"Bonjour"}).text)
        main.create(db.Agent(name="B",active=False),self.b)
        self.assertEqual(web.get("/directory",headers=headers).json(),[])
        main.remove(self.b)
        self.assertFalse(db.settings().homepage)

    def test_waiting_stream(self):
        import asyncio
        async def probe():
            loop=asyncio.get_running_loop()
            future=loop.create_future()
            frames=channels.follow(future,["Recherche"],loop.time(),0.01)
            first=await anext(frames)
            self.assertIn("status",first)
            self.assertFalse(future.done())
            self.assertIn("Recherche",await anext(frames))
            future.set_result((dict(text="Texte validé",sources=[]),None))
            self.assertIn("delta",await anext(frames))
            self.assertIn("done",await anext(frames))
        asyncio.run(probe())

    def test_timeout_redaction(self):
        import httpx
        main.rotate(self.a)
        key=main.config()["agents"][0]["widget"]
        with patch.object(channels,"answer",side_effect=httpx.ReadTimeout("private timeout details")):
            r=web.post("/chat/"+key,headers={"Origin":"https://site.invalid"},json={"message":"demande test"})
        self.assertIn('"error"',r.text)
        self.assertNotIn("private timeout details",r.text)
        self.assertIn("ReadTimeout",main.state()["events"][0]["detail"])

    def test_no_greeting_in_search(self):
        with patch.object(engine.engine,"embed",return_value=[1,0]) as embed:
            rag.answer(self.a,"Quels sont vos tarifs ?",["bonjour","Bonjour ! Comment puis-je vous aider ?"])
            embed.assert_called_once_with("Quels sont vos tarifs ?",True)
