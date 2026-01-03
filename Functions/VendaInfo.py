import disnake
from disnake.ext import commands
from datetime import *
from Functions.CarregarEmojis import *
from Functions.VerificarPerms import *

def _format_currency(value: float) -> str:
    try:
        value = float(value)
    except Exception:
        value = 0.0
    return f"R${value:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def ObterDatabase():
    with open("Database/Vendas/historicos.json") as f:
        db = json.load(f)
        return db

def ObterProduto(produtoID):
    with open("Database/Vendas/produtos.json") as f:
        db = json.load(f)
        try:
            produto = db[produtoID]
        except:
            produto = None
        return produto

def ObterCampo(produtoID, campoID):
    with open("Database/Vendas/produtos.json") as f:
        db = json.load(f)
        try:
            produto = db[produtoID]
            campo = produto["campos"][campoID]
        except:
            campo = None
        return campo

def ObterVendaPainel(inter: disnake.MessageInteraction, id: str):
    db = ObterDatabase()

    try:
        db[id]
    except:
        return None, None

    produto = ObterProduto(db[id]["produtoID"])
    campo = ObterCampo(db[id]["produtoID"], db[id]["campoID"])

    if not produto: produtoNome = "Não encontrado"
    else: produtoNome = produto["nome"]

    if not campo: campoNome = "Não encontrado"
    else: campoNome = campo["nome"]

    try:
        user = inter.guild.get_member(int(db[id]["server"]["usuario"]))
        userMention = user.mention
    except:
        userMention = "Não encontrado"

    valor = db[id]["info"]["valorFinal"]
    quantidade = db[id]["info"]["quantidade"]
    informacoes = f"{quantidade}x {produtoNome} - {campoNome}"
    compradoEm = f"<t:{int(datetime.strptime(db[id]["info"]["timestamp"], '%d/%m/%Y %H:%M').timestamp())}:F>"

    embed = disnake.Embed(
        title="Informações do pedido",
        color=disnake.Color(0x00FFFF),
        timestamp=datetime.now()
    )
    embed.add_field(
        name="Produto",
        value=f"`{produtoNome}`",
        inline=True
    )
    embed.add_field(
        name="Campo",
        value=f"`{campoNome}`",
        inline=True
    )
    embed.add_field(
        name="ID da Compra",
        value=f"`{id}`",
        inline=True
    )

    pagamento = db[id]["info"].get("pagamento", {})
    metodo = pagamento.get("metodo")
    try:
        saldo_usado = float(pagamento.get("saldo_usado", 0.0))
    except Exception:
        saldo_usado = 0.0
    saldo_line = ""
    if saldo_usado > 0:
        saldo_line = f"\nSaldo usado: {_format_currency(saldo_usado)}"
    if metodo == "Saldo":
        pagamento_tipo = "Saldo"
        pagamento_id = "Saldo interno"
    elif pagamento.get("paymentID"):
        pagamento_tipo = "Mercado Pago"
        pagamento_id = pagamento.get("paymentID")
    elif pagamento.get("txid"):
        pagamento_tipo = "EFI Bank"
        pagamento_id = pagamento.get("txid")
    elif pagamento.get("copiacola"):
        pagamento_tipo = "Semi Automatico"
        pagamento_id = "Nao disponivel"
    else:
        pagamento_tipo = "Nao definido"
        pagamento_id = "Nao disponivel"
    embed.add_field(
        name="Informações do pagamento",
        value=f"""
```
🏧 Pagamento: {pagamento_tipo}
🧾 ID do pagamento: {pagamento_id}{saldo_line}
🛒 Reembolsado: {"Sim" if db[id]["info"]["reembolso"] == True else "Não"}
```""",
        inline=False
    )
    
    embed.add_field(
        name="Tempo de compra",
        value=f"{compradoEm}",
        inline=False
    )
    embed.add_field(
        name="Informações da venda",
        value=f"`{informacoes}`",
        inline=True
    )
    embed.add_field(
        name="Valor Pago",
        value=f"`R${valor}`",
        inline=True
    )
    embed.add_field(
        name="Usuário",
        value=f"{userMention}",
        inline=True
    )

    supports_refund = bool(pagamento.get("paymentID")) or metodo == "Saldo"

    components = [
        disnake.ui.Button(
            style=disnake.ButtonStyle.red,
            label="Reembolsar",
            emoji=bancoBloqueado,
            custom_id=f"ReembolsarProduto_{id}",
            disabled = (not supports_refund) or db[id]["info"]["reembolso"]
        )
    ]

    return embed, components