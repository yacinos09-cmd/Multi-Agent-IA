"""Essai de bout en bout sur installation isolée et ports libres (~1,16 Go)."""

import os, subprocess, sys, time, tempfile
from pathlib import Path
import httpx


def test(root: Path) -> None:
    os.environ["STUDIO_ROOT"] = str(root)
    from db import APP, protect, Settings

    runtime = Path(sys.executable).with_name("pythonw.exe")
    p = subprocess.Popen([str(runtime), str(APP / "main.py"), "--background"])
    try:
        for _ in range(90):
            if p.poll() is not None:
                raise RuntimeError("Serveur arrêté au démarrage")
            if (root / "session.bin").is_file():
                try:
                    if httpx.get(
                        f"http://127.0.0.1:{Settings().port}/health", trust_env=False
                    ).is_success:
                        break
                except httpx.HTTPError:
                    pass
            time.sleep(1)
        else:
            raise TimeoutError("API non joignable")
        url, token = (
            protect((root / "session.bin").read_bytes(), True).decode().split("#")
        )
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
            p.wait(25)
    finally:
        if p.poll() is None:
            p.terminate()
            p.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        test(Path(root))
