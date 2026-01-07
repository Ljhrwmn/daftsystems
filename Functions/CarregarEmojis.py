import json
from pathlib import Path
from typing import Dict, Tuple

EMOJI_PATH = Path("Database/emojis.json")
_KNOWN_EMOJI_KEYS = [
    "negativo",
    "positivo",
    "carrinho",
    "voltar",
    "mais2",
    "menos2",
    "casa",
    "ligado",
    "desligado",
    "apagar",
    "config2",
    "config3",
    "ticket",
    "user",
    "carteira",
    "rotas",
    "editar",
    "canalText",
    "cargo",
    "reload",
    "preview",
    "embedE",
    "safety",
    "dev",
    "diretorio",
    "mensagem",
    "arrow",
    "clock",
    "bot",
    "mercadopagoE",
    "banco",
    "rendimentos",
    "caixa",
    "cupom",
    "attach",
    "db",
    "carregarAnimado",
    "procurar",
    "wand",
    "bag",
    "fantasma",
    "sino",
    "sino2",
    "brilhinho",
    "personalizarE",
    "cloud",
    "canal",
    "users",
    "dollar",
    "lupa",
    "efibankE",
    "fields",
    "recibo",
    "pedidoEntregue",
    "pedidoSolicitado",
    "produtoEntregue",
    "carrinhoCancelado",
    "pix",
    "bancoBloqueado",
    "pedidoRealizado",
    "atualizado",
    "save",
]


def _load_emojis() -> Dict[str, str]:
    if not EMOJI_PATH.exists():
        return {}
    with EMOJI_PATH.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


def _apply_emojis(mapping: Dict[str, str]) -> None:
    globals()["emojis"] = mapping
    for key, value in mapping.items():
        globals()[key] = value
    if "brilhinho" in mapping:
        globals()["rindo"] = mapping["brilhinho"]


def _seed_emojis() -> None:
    globals()["emojis"] = {}
    for key in _KNOWN_EMOJI_KEYS:
        globals()[key] = ""
    globals()["rindo"] = ""


def reload_emojis() -> Tuple[Dict[str, str], Dict[str, str]]:
    old = globals().get("emojis", {}) if isinstance(globals().get("emojis"), dict) else {}
    new = _load_emojis()
    _apply_emojis(new)
    return old, new


_seed_emojis()
emojis = _load_emojis()
_apply_emojis(emojis)
