"""Installation vérifiée et supervision des serveurs llama.cpp."""

import os, sys
import subprocess, time, zipfile, hashlib, shutil, threading, re, secrets
from urllib.parse import urlsplit
from pathlib import Path
import httpx
from db import APP, DATA, Settings, event
from hardware import detect, choose

status = {"state": "Initialisation", "percent": 0}


def download(s: Settings, key: str, target: Path) -> Path:
    url, digest, size = s.catalog[key]
    if not url.startswith("https://") or not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("Catalogue invalide")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".part")

    def valid(p):
        if not p.exists() or p.stat().st_size != size:
            return False
        with p.open("rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest() == digest

    status.update(state="Vérification " + key, percent=0)
    if valid(target):
        return target
    for i in range(4):
        try:
            offset = tmp.stat().st_size if tmp.exists() else 0
            if offset >= size:
                if valid(tmp):
                    tmp.replace(target)
                    return target
                tmp.unlink()
                offset = 0
            if shutil.disk_usage(target.parent).free < size - offset:
                raise ValueError("Disque insuffisant")
            status.update(
                state=("Reprise " if offset or i else "Téléchargement ") + key
            )
            with httpx.stream(
                "GET",
                url,
                headers={"Range": f"bytes={offset}-", "Accept-Encoding": "identity"},
                follow_redirects=True,
                timeout=90,
            ) as r:
                r.raise_for_status()
                if r.status_code == 200:
                    offset = 0
                elif not r.headers.get("content-range", "").startswith(
                    f"bytes {offset}-"
                ):
                    raise ValueError("Plage incorrecte")
                with tmp.open("ab" if offset else "wb") as f:
                    for block in r.iter_bytes(512 * 1024):
                        if f.tell() + len(block) > size:
                            raise ValueError("Taille incorrecte")
                        f.write(block)
                        status["percent"] = round(100 * f.tell() / size, 1)
            if not valid(tmp):
                raise ValueError("SHA-256 incorrect pour " + key)
            tmp.replace(target)
            return target
        except (httpx.HTTPError, OSError, ValueError):
            if i == 3:
                raise
            time.sleep(2**i)
    raise RuntimeError()


def port(s: Settings) -> int:
    u = urlsplit(s.engine)
    if (
        u.scheme != "http"
        or u.hostname != "127.0.0.1"
        or not u.port
        or u.port >= 65535
        or u.port < 1024
        or s.port in (u.port, u.port + 1)
    ):
        raise ValueError("URL attendue http://127.0.0.1:<port> et deux ports libres")
    return u.port


class Engine:
    def __init__(self):
        self.procs = []
        self.ready = False
        self.lock = threading.RLock()
        self.gate = threading.BoundedSemaphore(1)
        self.key = secrets.token_hex(32)

    def stop(self):
        self.ready = False
        for p in self.procs:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(6)
                except subprocess.TimeoutExpired:
                    p.kill()
        self.procs.clear()

    def setup(self, s: Settings):
        if not self.lock.acquire(False):
            return
        try:
            self.stop()
            self.s = s
            self.base = port(s)
            h = detect(s.models)
            b, t = choose(h, s.backend)
            self.model = s.model if s.model != "Auto" else s.profiles[t]
            self.ctx = min(s.context, [3072, 4096, 8192, 32768][t])
            self.slots = s.concurrency if t else 1
            self.gate = threading.BoundedSemaphore(self.slots)
            status.update(
                hardware=h,
                model=self.model,
                warning="CPU ou mémoire réduite : latence élevée" if not t else "",
            )
            self.paths = []
            for k in [self.model, s.embed]:
                if not re.fullmatch(r"[A-Za-z0-9_.-]+", k):
                    raise ValueError("Nom modèle invalide")
                self.paths.append(download(s, k, Path(s.models) / (k + ".gguf")))
            try:
                self.launch(b, s.layers if s.layers >= 0 else 999)
            except RuntimeError:
                if not s.oom or b == "CPU":
                    raise
                self.recover()
        except Exception as e:
            self.stop()
            status.update(state="Erreur : " + str(e)[:220])
            event("bootstrap", type(e).__name__)
        finally:
            self.lock.release()

    def recover(self):
        self.ctx = max(2048, self.ctx // 2)
        status.update(warning="Repli CPU après échec du moteur")
        event("repli", "Reprise CPU")
        self.launch("CPU", 0)

    def launch(self, b: str, layers: int):
        self.stop()
        self.backend = b
        folder = APP / "engines" / b / self.s.catalog[b][1][:12]
        for k in [b, "cudart"] if b == "CUDA" else [b]:
            archive = download(self.s, k, folder / (k + ".zip"))
            with zipfile.ZipFile(archive) as z:
                for member in z.infolist():
                    name = Path(member.filename).name
                    if name.lower().endswith((".dll", "llama-server.exe")):
                        with z.open(member) as src, (folder / name).open("wb") as dest:
                            shutil.copyfileobj(src, dest)
        status.update(state="Chargement " + b, backend=b, context=self.ctx, percent=100)
        for i, path in enumerate(self.paths):
            args = [
                str(folder / "llama-server.exe"),
                "-m",
                str(path),
                "--host",
                "127.0.0.1",
                "--port",
                str(self.base + i),
                "--api-key",
                self.key,
                "-ngl",
                str(0 if i or b == "CPU" else layers),
                "-c",
                str(2048 if i else self.ctx * self.slots),
                "-np",
                str(1 if i else self.slots),
            ]
            if i:
                args += ["--embedding", "--pooling", "mean"]
            try:
                with (DATA / "logs" / "engine.log").open("ab") as log:
                    p = subprocess.Popen(
                        args,
                        stdout=log,
                        stderr=log,
                        cwd=folder,
                        env={
                            **os.environ,
                            "PATH": str(Path(sys.executable).parent)
                            + os.pathsep
                            + os.environ.get("PATH", ""),
                        },
                        creationflags=0x08000000,
                    )
            except OSError as e:
                raise RuntimeError("Impossible de lancer llama-server") from e
            self.procs.append(p)
            for _ in range(300):
                if p.poll() is not None:
                    raise RuntimeError("Échec moteur, consulter logs/engine.log")
                try:
                    if (
                        httpx.get(
                            f"http://127.0.0.1:{self.base + i}/health",
                            headers={"Authorization": "Bearer " + self.key},
                            trust_env=False,
                            timeout=2,
                        ).status_code
                        == 200
                    ):
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(1)
            else:
                raise RuntimeError("Délai de chargement dépassé")
        self.ready = True
        status.update(state="Prêt")

    def request(self, i: int, body: dict) -> dict:
        if not self.ready:
            raise RuntimeError("Moteur indisponible")
        path = ["chat/completions", "embeddings"][i]
        for attempt in range(2):
            try:
                r = httpx.post(
                    f"http://127.0.0.1:{self.base + i}/v1/{path}",
                    json=body,
                    headers={"Authorization": "Bearer " + self.key},
                    trust_env=False,
                    timeout=httpx.Timeout(300 if i == 0 else 90,connect=5),
                )
                r.raise_for_status()
                return r.json()
            except httpx.HTTPError as e:
                if isinstance(e,httpx.TimeoutException) or attempt or not self.s.oom or self.backend == "CPU":
                    raise
                if (
                    isinstance(e, httpx.HTTPStatusError)
                    and e.response.status_code < 500
                    and not re.search("memory|oom", e.response.text, re.I)
                ):
                    raise
                with self.lock:
                    if self.backend != "CPU":
                        try:
                            self.recover()
                        except Exception:
                            self.stop()
                            status["state"] = "Erreur de repli"
                            raise
        raise RuntimeError()

    def embed(self, text: str, query: bool = False) -> list[float]:
        prefix = (
            ("search_query: " if query else "search_document: ")
            if self.s.embed == "Nomic"
            else ""
        )
        return self.request(1, {"input": prefix + text, "model": self.s.embed})["data"][
            0
        ]["embedding"]


engine = Engine()
