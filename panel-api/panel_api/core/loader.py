import importlib
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import List

from fastapi import APIRouter


@dataclass(frozen=True)
class ModuleInfo:
    name: str
    router: APIRouter
    module: object


def load_modules(strict: bool = True) -> List[ModuleInfo]:
    modules: List[ModuleInfo] = []
    modules_dir = Path(__file__).resolve().parents[1] / "modules"

    for path in sorted(modules_dir.glob("*.py")):
        if path.name.startswith("_") or path.name == "__init__.py":
            continue
        module_name = f"panel_api.modules.{path.stem}"
        try:
            module = importlib.import_module(module_name)
        except Exception:
            logging.exception("Falha ao carregar modulo %s", module_name)
            if strict:
                raise
            continue
        router = getattr(module, "router", None)
        if not isinstance(router, APIRouter):
            logging.warning("Modulo %s sem router valido, ignorado", module_name)
            continue
        name = getattr(module, "MODULE_ID", path.stem)
        modules.append(ModuleInfo(name=str(name), router=router, module=module))

    return modules
