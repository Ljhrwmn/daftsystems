from disnake import *
import json
from datetime import *

from Functions.Auditoria import audit_write_json

####################################################################################

def ObterCanais():
    with open("Database/Server/canais.json") as canais:
        db = json.load(canais)
        return db

def ObterCargos():
    with open("Database/Server/cargos.json") as canais:
        db = json.load(canais)
        return db

####################################################################################

def _write_json(path: str, payload):
    with open(path, "w", encoding="utf-8") as arquivo:
        json.dump(payload, arquivo, indent=4, ensure_ascii=False)


def salvarCanaisDatabase(canais):
    audit_write_json("Database/Server/canais.json", canais, writer=_write_json)

async def removerCanal(canal: str):
    canais = ObterCanais()
    canal_chave = canal.lower()

    if canal_chave in canais:
        canais[canal_chave] = None
        salvarCanaisDatabase(canais)


####################################################################################

def salvarCargosDatabase(cargos):
    audit_write_json("Database/Server/cargos.json", cargos, writer=_write_json)

async def removerCargo(cargo: str):
    cargos = ObterCargos()
    cargo_chave = cargo.lower()

    if cargo_chave in cargos:
        cargos[cargo_chave] = None
        salvarCargosDatabase(cargos)
