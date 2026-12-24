"""Essai de bout en bout sur installation isolée et ports libres (~1,16 Go)."""

import os, subprocess, sys, tempfile, time
from pathlib import Path
import httpx


def owner(pipe) -> None:
    import main
    main.window = pipe.send
    main.run()


def test(root: Path) -> None:
    os.environ["STUDIO_ROOT"] = str(root)
    from db import APP, Settings

    # Harnais isolé : intercepter l’ouverture de la fenêtre sur le runner sans bureau.
    import multiprocessing as mp
    parent, child = mp.Pipe(duplex=False)
    p = mp.Process(target=owner, args=(child,))
    p.start()
    try:
        if not parent.poll(50):
            raise TimeoutError("Administration indisponible")
        link = parent.recv()
        url, token = link.split("#")
        assert not (root / "session.bin").exists()
        assert httpx.get(f"http://127.0.0.1:{Settings().port}/health",trust_env=False).is_success

        # Même dossier puis dossier d’installation différent, sans fichier de session.
        for folder in (root, root / "YAS AI" / "StudioIA"):
            folder.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [str(Path(sys.executable).with_name("pythonw.exe")), str(APP / "main.py")],
                env={**os.environ, "STUDIO_ROOT": str(folder)}, timeout=25, check=True,
            )
            assert parent.poll(15) and parent.recv() == link, "Réouverture impossible"
            assert not (folder / "session.bin").exists()
        print("Double lancement et changement de dossier OK")
        with httpx.Client(
            base_url=url, headers={"X-Admin": token}, trust_env=False, timeout=200
        ) as client:

            def post(path: str, **kwargs):
                res = client.post(path, **kwargs)
                res.raise_for_status()
                return res.json()

            assert client.get("/").is_success
            opts = client.get("/config").json()["settings"]
            opts["backend"] = "CPU"
            post("/settings", json=opts)
            post("/action/start")
            for _ in range(480):
                status = client.get("/state").json()["status"]
                state = status["state"]
                if state == "Prêt":
                    break
                if state.startswith("Erreur"):
                    raise RuntimeError(state)
                time.sleep(1)
            else:
                raise TimeoutError("Chargement")
            post("/action/test")
            aid = post(
                "/agent", json={"name": "Accueil", "temperature": 0, "threshold": 0.1}
            )

            def ask(question):
                result = post("/ask/" + aid, json={"message": question})
                print("Essai", ascii(result["text"]))
                return result

            assert "Bonjour" in ask("Bonjour !")["text"]
            assert not ask("Bonjour, quels sont vos tarifs ?")["sources"]
            general = ask("Quelle est la capitale de la France ?")
            assert "Paris" in general["text"] and not general["sources"]
            opts["homepage"] = aid
            post("/settings", json=opts)
            with httpx.Client(base_url=f"http://127.0.0.1:{opts['port']}", trust_env=False, headers={"X-Studio":"chat"}) as visitor:
                assert visitor.get("/").status_code == 200
                assert visitor.get("/directory").json()[0]["id"] == aid
                assert "Bonjour" in visitor.post("/talk/"+aid, json={"message":"Bonjour"}).text
            post("/share/" + aid + "/web")
            code = client.get("/config").json()["agents"][0]["links"]["web"]
            for channel in (opts["chat_port"], opts["port"]):
                with httpx.Client(
                    base_url=f"http://127.0.0.1:{channel}",
                    trust_env=False,
                    headers={"X-Studio": "chat", "X-Link": code},
                ) as chat:
                    assert (
                        chat.get("/chat").is_success and chat.get("/chat.js").is_success
                    )
                    assert chat.get("/directory").json()[0]["id"] == aid
                    assert (
                        "Bonjour"
                        in chat.post("/talk/" + aid, json={"message": "Bonjour"}).text
                    )
            did = post(
                "/upload/" + aid,
                files={
                    "file": (
                        "guide.txt",
                        "Horaires de la bibliothèque. Lundi : ouverture à 9 heures. Samedi : fermeture à 17 heures.".encode(),
                    )
                },
            )
            for _ in range(70):
                doc = next(
                    d for d in client.get("/state").json()["docs"] if d["id"] == did
                )
                if doc["state"] == "ready":
                    break
                if doc["state"] == "error":
                    raise ValueError(doc["error"])
                time.sleep(1)
            else:
                raise TimeoutError("Indexation")
            with httpx.Client(base_url=f"http://127.0.0.1:{opts['port']}", trust_env=False, timeout=180, headers={"X-Studio":"chat"}) as visitor:
                with visitor.stream("POST", "/talk/"+aid, json={"message":"À quelle heure ouvre la bibliothèque le lundi ?", "history":["bonjour","Bonjour ! Comment puis-je vous aider ?"]}) as response:
                    response.raise_for_status()
                    frames = response.iter_lines()
                    assert '"status"' in next(frames)
                    rest = "".join(frames)
                    assert '"done": true' in rest and "guide.txt" in rest and '"error"' not in rest
                    print("SSE et citation via le chat public OK")
            result = post(
                "/ask/" + aid,
                json={"message": "À quelle heure ouvre la bibliothèque le lundi ?"},
            )
            print("Réponse CPU", result)
            assert (
                "9" in result["text"]
                and "17" not in result["text"]
                and result["sources"][0]["name"] == "guide.txt"
            )
            post(
                "/agent?aid=" + aid,
                json={
                    "name": "Commercial",
                    "tasks": True,
                    "mission": "Rédiger des publicités pour une librairie",
                    "temperature": 0.1,
                },
            )
            copy = ask("Rédige un slogan très court pour une librairie de quartier.")
            assert copy["text"] and "Je ne trouve pas" not in copy["text"]
            post("/action/quit")
            p.join(25)
            assert p.exitcode == 0
            print("Arrêt du serveur OK")
        # Vérifier que le verrou a été libéré après arrêt.
        os.environ["STUDIO_ROOT"] = str(folder)
        p = mp.Process(target=owner, args=(child,))
        p.start()
        assert parent.poll(45), "Redémarrage impossible"
        reopened = parent.recv()
        assert reopened != link
        address, auth = reopened.split("#")
        with httpx.Client(base_url=address, headers={"X-Admin":auth},trust_env=False) as client:
            assert client.get("/config").is_success
            assert client.post("/action/quit").is_success
        p.join(25)
        assert p.exitcode == 0
        print("Redémarrage dans le second dossier OK")
    finally:
        if p.is_alive():
            p.terminate()
            p.join(10)
        parent.close()
        child.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        test(Path(root))
