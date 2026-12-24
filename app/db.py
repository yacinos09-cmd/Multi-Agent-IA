"""Stockage local. Un processus par profil Windows."""

import os, sqlite3, json, ctypes as ct, secrets
from contextlib import contextmanager
from pathlib import Path
from typing import Literal, Iterator
from pydantic import BaseModel, Field, ConfigDict, field_validator

APP = Path(__file__).resolve().parent
ROOT = Path(os.getenv("STUDIO_ROOT", APP.parent))
pointer = ROOT / "location.txt"
DATA = (
    Path(pointer.read_text(encoding="utf8").strip())
    if pointer.exists()
    else ROOT / "data"
)
DOC = DATA / "documents"
CAT = json.loads((APP / "catalog.json").read_text())


class Agent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=100)
    description: str = ""
    domain: str = ""
    language: str = "fr"
    mission: str = Field("", max_length=700)
    audience: str = Field("", max_length=180)
    tone: str = Field("Professionnel", max_length=80)
    output_style: str = Field("Réponse directe", max_length=120)
    welcome: str = Field("", max_length=400)
    suggestions: list[str] = Field(default_factory=list, max_length=8)
    memory: int = Field(3, ge=0, le=6)
    tasks: bool = False
    general_knowledge: bool = True
    system_prompt: str = "Réponds naturellement, avec clarté et bienveillance."

    @field_validator("system_prompt")
    @classmethod
    def upgrade_default(cls, value: str) -> str:
        # Seule la consigne livrée en version 1.0 est remplacée.
        if (
            value
            == "Sélectionne uniquement les passages répondant directement à la question."
        ):
            return cls.model_fields["system_prompt"].default
        return value

    temperature: float = Field(0.1, ge=0, le=2)
    max_tokens: int = Field(192, ge=8, le=1024)
    top_k: int = Field(4, ge=1, le=16)
    threshold: float = Field(0.52, ge=0, le=1)
    fallback: str = Field(
        "Je ne trouve pas cette information dans mes documents.",
        min_length=1,
        max_length=500,
    )
    active: bool = True
    origins: list[str] = []


class Settings(BaseModel):
    backend: Literal["Auto", "CPU", "CUDA", "Vulkan", "ROCm", "SYCL"] = "Auto"
    layers: int = Field(-1, ge=-1, le=999)
    context: int = Field(8192, ge=2048, le=65536)
    model: str = "Auto"
    profiles: list[str] = Field(["1.5B", "3B", "7B", "14B"], min_length=4, max_length=4)
    embed: str = "Nomic"
    engine: str = "http://127.0.0.1:18181"
    concurrency: int = Field(1, ge=1, le=2)
    oom: bool = True
    paused: bool = False
    token: str = ""
    wa_number: str = Field("", pattern=r"^(?:[1-9]\d{6,14})?$")
    chat_port: int = Field(8766, ge=1024, le=65535)
    phone: str = Field("", pattern=r"^\d*$")
    waba: str = Field("", pattern=r"^\d*$")
    verify: str = ""
    secret: str = ""
    route: str = ""
    graph: str = CAT["graph"]
    port: int = Field(8765, ge=1024, le=65535)
    public: str = ""
    homepage: str = ""  # Publication volontaire, distincte du partage par lien.
    proxy_ip: bool = False
    cors: bool = False
    rpm: int = Field(12, ge=1, le=1000)
    limit: int = Field(800, ge=10, le=5000)
    models: str = str(ROOT / "models")
    data: str = str(DATA)
    retention: int = Field(14, ge=1, le=365)
    catalog: dict = CAT["files"]
    autostart: bool = False


def protect(raw: bytes, undo: bool = False) -> bytes:
    # L'option de test ne fonctionne que sous Unix.
    if os.name != "nt":
        if os.getenv("STUDIO_TEST") != "1":
            raise RuntimeError("DPAPI Windows requis")
        from cryptography.fernet import Fernet

        key = DATA / "test.key"
        if not key.exists():
            key.write_bytes(Fernet.generate_key())
        f = Fernet(key.read_bytes())
        return f.decrypt(raw) if undo else f.encrypt(raw)

    class Blob(ct.Structure):
        _fields_ = [("size", ct.c_uint32), ("data", ct.c_void_p)]

    buf = ct.create_string_buffer(raw)
    src = Blob(len(raw), ct.addressof(buf))
    dst = Blob()
    fn = (
        ct.windll.crypt32.CryptUnprotectData
        if undo
        else ct.windll.crypt32.CryptProtectData
    )
    if not fn(ct.byref(src), None, None, None, None, 1, ct.byref(dst)):
        raise ct.WinError()
    try:
        return ct.string_at(dst.data, dst.size)
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(dst.data))


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    c = sqlite3.connect(DATA / "studio.db", timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    try:
        with c:
            yield c
    finally:
        c.close()


def init() -> None:
    for d in (DOC, DATA / "logs", DATA / "backups"):
        d.mkdir(exist_ok=True, parents=True)
    with db() as c:
        c.executescript((APP / "schema.sql").read_text())
        c.execute("update documents set state='queued' where state='running'")
        c.execute("update messages set state='queued' where state='running'")
        c.execute(
            "update messages set state='uncertain',payload=NULL where state='sending'"
        )


def settings() -> Settings:
    with db() as c:
        r = c.execute("select payload from settings").fetchone()
    return Settings.model_validate_json(protect(r[0], True)) if r else Settings()


def save(s: Settings) -> None:
    with db() as c:
        c.execute(
            "replace into settings values(1,?)",
            (protect(s.model_dump_json().encode()),),
        )


def event(kind: str, detail: str) -> None:
    with db() as c:
        c.execute("insert into events(kind,detail) values(?,?)", (kind, detail[:300]))


def agent(aid: str) -> Agent:
    with db() as c:
        r = c.execute("select config from agents where id=?", (aid,)).fetchone()
    if not r:
        raise ValueError("Agent introuvable")
    return Agent.model_validate_json(r[0])


def uid() -> str:
    return secrets.token_hex(16)
