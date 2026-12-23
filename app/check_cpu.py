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
            did = post(
                "/upload/" + aid,
                files={
                    "file": (
                        "guide.txt",
                        "La bibliothèque ouvre à 9 heures le lundi.".encode(),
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
                "9 heures" in result["text"]
                and result["sources"][0]["name"] == "guide.txt"
            )
            post("/action/quit")
            p.wait(25)
    finally:
        if p.poll() is None:
            p.terminate()
            p.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        test(Path(root))
