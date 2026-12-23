"""Essai d'intégration volontaire sur une machine de build vierge (~1,16 Go)."""

import tempfile, os
from pathlib import Path

with tempfile.TemporaryDirectory() as root:
    os.environ["STUDIO_ROOT"] = root
    from db import init, Settings
    from engine import engine, status

    init()
    try:
        engine.setup(Settings(backend="CPU"))
        if not engine.ready:
            raise RuntimeError(status["state"])
        vector = engine.embed("Essai local", True)
        assert len(vector) > 32
        result = engine.request(
            0,
            dict(
                model=engine.model,
                messages=[{"role": "user", "content": "Écris OK."}],
                max_tokens=12,
            ),
        )
        assert result["choices"][0]["message"]["content"]
        print("CPU OK", len(vector))
    finally:
        engine.stop()
