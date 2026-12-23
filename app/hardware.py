"""DXGI énumère les adaptateurs sans exiger le SDK d'un constructeur."""

import ctypes as c, uuid, os, shutil, subprocess
from pathlib import Path


def adapters() -> list[dict]:
    if os.name != "nt":
        return []
    P = c.c_void_p
    U = c.c_uint32
    L = c.c_uint64

    class Desc(c.Structure):
        _fields_ = [
            ("name", c.c_wchar * 128),
            ("ids", U * 4),
            ("dedicated", L),
            ("system", L),
            ("shared", L),
            ("luid", L),
            ("flags", U),
        ]

    class Info(c.Structure):
        _fields_ = [("budget", L), ("used", L), ("available", L), ("reserved", L)]

    def call(obj, index, *types):
        address = c.cast(obj, c.POINTER(c.POINTER(P)))[0][index]
        return c.WINFUNCTYPE(c.c_long, P, *types)(address)

    def guid(s):
        return c.create_string_buffer(uuid.UUID(s).bytes_le)

    factory = P()
    if c.windll.dxgi.CreateDXGIFactory1(
        guid("770aae78-f26f-4dba-a829-253c83d1b387"), c.byref(factory)
    ):
        return []
    out = []
    for i in range(32):
        a = P()
        if call(factory, 12, U, P)(factory, i, c.byref(a)):
            break
        d = Desc()
        a3 = P()
        free = None
        call(a, 10, P)(a, c.byref(d))
        if not call(a, 0, P, P)(
            a, guid("645967a4-1392-4310-a798-8053ce3e93fd"), c.byref(a3)
        ):
            m = Info()
            if not call(a3, 14, U, U, P)(a3, 0, 0, c.byref(m)):
                free = max(0, m.budget - m.used)
            call(a3, 2)(a3)
        if not d.flags & 2:
            out.append(
                dict(
                    name=d.name,
                    total=d.dedicated,
                    free=free,
                    vendor={0x10DE: "NVIDIA", 0x1002: "AMD", 0x8086: "Intel"}.get(
                        d.ids[0], "Autre"
                    ),
                )
            )
        call(a, 2)(a)
    call(factory, 2)(factory)
    return out


def detect(folder: str) -> dict:
    path = Path(folder)
    path.mkdir(parents=True, exist_ok=True)
    runtimes = []
    for name, dll in [
        ("CUDA", "nvcuda.dll"),
        ("Vulkan", "vulkan-1.dll"),
        ("ROCm", "amdhip64.dll"),
        ("SYCL", "ze_loader.dll"),
    ]:
        if os.name == "nt":
            try:
                c.WinDLL(dll)
                runtimes.append(name)
            except OSError:
                pass
    gpus = sorted(adapters(), key=lambda g: g["total"], reverse=True)
    if shutil.which("nvidia-smi"):
        try:
            rows = subprocess.check_output(
                [
                    "nvidia-smi",
                    "--query-gpu=memory.free",
                    "--format=csv,noheader,nounits",
                ],
                timeout=5,
                text=True,
                creationflags=0x08000000,
            ).splitlines()
            nv = [g for g in gpus if g["vendor"] == "NVIDIA"]
            if len(nv) == len(rows) == 1:
                nv[0]["free"] = int(rows[0]) * 2**20
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return dict(gpus=gpus, runtimes=runtimes, disk=shutil.disk_usage(path).free)


def choose(h: dict, backend: str) -> tuple[str, int]:
    g = next(iter(h["gpus"]), dict(total=0, vendor=""))
    v = g["total"] / 2**30
    if backend == "Auto":
        backend = "CPU"
        if v >= 6:
            for b in (
                {"NVIDIA": "CUDA", "AMD": "Vulkan", "Intel": "Vulkan"}.get(
                    g["vendor"], "Vulkan"
                ),
                "Vulkan",
                "ROCm" if g["vendor"] == "AMD" else "CPU",
            ):
                if b in h["runtimes"]:
                    backend = b
                    break
    return backend, 0 if backend == "CPU" else sum(v >= n for n in (6, 12, 24))
