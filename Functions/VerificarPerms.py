import json
import disnake

def _load_config():
    try:
        with open("config.json", "r", encoding="utf-8") as config_file:
            data = json.load(config_file)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}

def _normalize_owner_access(value):
    text = str(value or "").strip().lower()
    if not text:
        return "tudo"
    simple = text.replace(" ", "").replace("-", "_")
    if simple in ("tudo", "all", "full"):
        return "tudo"
    if "vendas" in simple and "ticket" in simple:
        return "vendas_tickets"
    if "oauth" in simple or "ecloud" in simple:
        return "oauth"
    if "ticket" in simple:
        return "ticket"
    if "vendas" in simple:
        return "vendas"
    return "tudo"

def _owner_access_allows(access, sistema):
    if access == "tudo":
        return True
    if access == "vendas_tickets":
        return sistema in ("vendas", "ticket")
    if access == "oauth":
        return sistema == "ecloud"
    if access == "ticket":
        return sistema == "ticket"
    if access == "vendas":
        return sistema == "vendas"
    return True

def _normalize_system_name(value):
    text = str(value or "").strip().lower()
    if not text:
        return ""
    simple = text.replace(" ", "").replace("-", "_")
    for key, target in (
        ("vendas", "vendas"),
        ("venda", "vendas"),
        ("loja", "vendas"),
        ("store", "vendas"),
        ("pedido", "vendas"),
        ("order", "vendas"),
        ("carrinho", "vendas"),
        ("checkout", "vendas"),
        ("saldo", "vendas"),
        ("wallet", "vendas"),
        ("ticket", "ticket"),
        ("suporte", "ticket"),
        ("support", "ticket"),
        ("oauth2", "ecloud"),
        ("oauth", "ecloud"),
        ("ecloud", "ecloud"),
    ):
        if key in simple:
            return target
    return simple

def verificar_acesso_sistema(user_id, sistema):
    sistema_norm = _normalize_system_name(sistema)
    if sistema_norm not in ("vendas", "ticket", "ecloud"):
        return True, ""
    config = _load_config()
    bloqueios = config.get("bloqueios", {}) if isinstance(config.get("bloqueios"), dict) else {}
    if bool(bloqueios.get(sistema_norm, False)):
        return False, f"Sistema {sistema_norm} bloqueado no config."
    owner_id = config.get("owner")
    if owner_id is not None and str(user_id) == str(owner_id):
        access = _normalize_owner_access(config.get("owner_access"))
        if not _owner_access_allows(access, sistema_norm):
            return False, f"Owner sem acesso ao sistema {sistema_norm}."
    return True, ""

def verificar_permissao(user_id):
    try:
        with open("Database/perms.json", "r") as perms_file:
            perms = json.load(perms_file)
    except FileNotFoundError:
        return False

    return str(user_id) in perms

def VerificarDM(inter: disnake.MessageInteraction):
    try:
        nome = inter.guild.name
    except:
        return False
    
    if not nome: return False
    return True

def verificar_owner(user_id):
    config = _load_config()
    return str(user_id) == str(config.get("owner"))
