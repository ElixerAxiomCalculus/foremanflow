"""Shows that an installed set of packages works before it is trusted: python -m app.selfcheck basic | full"""

from __future__ import annotations

import importlib
import json
import sys


def check(size: str) -> dict[str, int]:
    """Loads the whole program and solves one small known problem."""
    import numpy as np
    from scipy.optimize import linprog

    from app.core.registry import Registry
    from app.core.settings import get_settings
    from app.main import create_app

    settings = get_settings()
    built = Registry(settings.architecture_file).load()
    if built.missing():
        raise RuntimeError("agents are missing")
    routes = len(create_app(settings.model_copy(update={"app_env": "development"})).routes)
    found = linprog(np.array([1.0, 2.0]), A_ub=[[-1.0, -1.0]], b_ub=[-1.0])
    if abs(found.fun - 1.0) > 1e-9:
        raise RuntimeError("the solver gives a wrong result")
    if size != "basic":
        for name in ("torch", "transformers", "sentence_transformers", "gliner", "docling.document_converter"):
            importlib.import_module(name)
    return {"agents": len(built.agents), "routes": routes}


if __name__ == "__main__":
    print(json.dumps({"ok": True} | check(sys.argv[1])))
