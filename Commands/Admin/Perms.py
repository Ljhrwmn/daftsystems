import disnake
from disnake.ext import commands
from typing import Any, Dict, List, Optional, Tuple

from Functions.CarregarEmojis import *  # noqa: F403
from Functions.VerificarPerms import load_perms_db, save_perms_db, verificar_acesso_sistema, verificar_permissao
from Functions.Auditoria import audit_context


PERM_GROUPS = [
    {
        "id": "geral",
        "label": "Geral",
        "desc": "Acesso base e controles globais.",
        "scopes": [
            {"key": "*", "label": "Acesso total", "desc": "Libera todas as permissoes."},
            {"key": "panel", "label": "/panel", "desc": "Permite abrir o painel."},
            {"key": "perms.manage", "label": "/perms", "desc": "Gerenciar permissoes."},
        ],
    },
    {
        "id": "painel",
        "label": "Painel",
        "desc": "Botoes principais do /panel.",
        "scopes": [
            {"key": "vendas.panel", "label": "Vendas", "desc": "Acesso ao painel de vendas."},
            {"key": "ticket.panel", "label": "Ticket", "desc": "Acesso ao painel de tickets."},
            {"key": "boasvindas.panel", "label": "Boas-vindas", "desc": "Acesso ao painel de boas-vindas."},
            {"key": "acoes_auto.panel", "label": "Acoes auto", "desc": "Acesso ao painel de acoes automaticas."},
            {"key": "personalizacao.panel", "label": "Personalizacao", "desc": "Acesso ao painel de personalizacao."},
            {"key": "ecloud.panel", "label": "daftCloud", "desc": "Acesso ao painel daftCloud."},
            {"key": "rendimentos.panel", "label": "Rendimentos", "desc": "Acesso ao painel de rendimentos."},
            {"key": "definicoes.panel", "label": "Definicoes", "desc": "Acesso ao painel de definicoes."},
            {"key": "giveaways.panel", "label": "Giveaways", "desc": "Acesso ao painel de giveaways."},
            {"key": "protecao.panel", "label": "Protecao", "desc": "Acesso ao painel de protecao."},
            {"key": "estatisticas.panel", "label": "Estatisticas", "desc": "Acesso ao painel de estatisticas."},
        ],
    },
    {
        "id": "auditoria",
        "label": "Auditoria",
        "desc": "Logs e configuracoes de auditoria.",
        "scopes": [
            {"key": "auditoria.view", "label": "/auditoria", "desc": "Ver registros de auditoria."},
            {"key": "auditoria.manage", "label": "Gerenciar auditoria", "desc": "Configurar auditoria."},
        ],
    },
    {
        "id": "vendas",
        "label": "Vendas",
        "desc": "Gerenciamento completo do sistema de vendas.",
        "scopes": [
            {"key": "vendas.produtos", "label": "Produtos", "desc": "Criar, editar e remover produtos."},
            {"key": "vendas.campos", "label": "Campos", "desc": "Configurar campos dos produtos."},
            {"key": "vendas.estoque", "label": "Estoque", "desc": "Gerenciar itens de estoque."},
            {"key": "vendas.cupons", "label": "Cupons", "desc": "Gerenciar cupons e descontos."},
            {"key": "vendas.marca", "label": "Marca", "desc": "Instrucoes e identidade visual."},
            {"key": "vendas.config", "label": "Configuracoes", "desc": "Regras e ajustes avancados."},
            {"key": "vendas.loja", "label": "Loja", "desc": "Personalizar loja e vitrine."},
            {"key": "vendas.saldo", "label": "Saldo", "desc": "Acesso ao painel de saldo."},
            {"key": "vendas.assinaturas", "label": "Assinaturas", "desc": "Gerenciar assinaturas."},
            {"key": "vendas.pedidos", "label": "Pedidos", "desc": "Visualizar informacoes de pedidos."},
            {"key": "vendas.entregas", "label": "Entregas", "desc": "Entregas manuais de produtos."},
        ],
    },
    {
        "id": "ticket",
        "label": "Ticket",
        "desc": "Configurar sistema de tickets e categorias.",
        "scopes": [
            {"key": "ticket.tickets", "label": "Tickets", "desc": "Criar, editar e remover tickets."},
            {"key": "ticket.config", "label": "Config", "desc": "Config geral do ticket."},
            {"key": "ticket.avancado", "label": "Avancado", "desc": "Painel avancado do ticket."},
            {"key": "ticket.horario", "label": "Horario", "desc": "Horario de atendimento."},
            {"key": "ticket.verificacao", "label": "Verificacao", "desc": "Regras de verificacao."},
            {"key": "ticket.transcripts", "label": "Transcripts", "desc": "Transcripts do ticket."},
            {"key": "ticket.ai", "label": "IA", "desc": "Configurar IA do ticket."},
            {"key": "ticket.ai_api", "label": "IA API", "desc": "Configurar API da IA."},
            {"key": "ticket.paineis", "label": "Paineis", "desc": "Paineis do ticket."},
            {"key": "ticket.mensagens_extras", "label": "Mensagens extras", "desc": "Mensagens extras do ticket."},
            {"key": "ticket.fechamento", "label": "Fechamento", "desc": "Regras de fechamento."},
            {"key": "ticket.formulario", "label": "Formulario", "desc": "Formulario por categoria."},
            {"key": "ticket.bloqueios", "label": "Bloqueios", "desc": "Cargos bloqueados por categoria."},
            {"key": "ticket.categorias", "label": "Categorias", "desc": "Categorias e estrutura."},
            {"key": "ticket.permissoes", "label": "Permissoes", "desc": "Permissoes de ticket."},
            {"key": "ticket.mensagens", "label": "Mensagens", "desc": "Mensagens e templates."},
            {"key": "ticket.auto_close", "label": "Auto-close", "desc": "Fechamento automatico."},
            {"key": "ticket.canal", "label": "Categoria canal", "desc": "Canal e categoria do ticket."},
            {"key": "ticket.sync", "label": "Sync", "desc": "Preview, enviar e sincronizar."},
        ],
    },
    {
        "id": "ticket_acoes",
        "label": "Ticket Acoes",
        "desc": "Acoes dentro do ticket.",
        "scopes": [
            {"key": "ticket.action.panel_atendente", "label": "Painel atendente", "desc": "Abrir painel do atendente."},
            {"key": "ticket.action.panel_usuario", "label": "Painel usuario", "desc": "Abrir painel do usuario."},
            {"key": "ticket.action.info", "label": "Info", "desc": "Ver informacoes do ticket."},
            {"key": "ticket.action.claim", "label": "Assumir", "desc": "Assumir ou desassumir tickets."},
            {"key": "ticket.action.remind", "label": "Lembrar", "desc": "Enviar lembretes ao usuario."},
            {"key": "ticket.action.close", "label": "Fechar", "desc": "Fechar tickets."},
            {"key": "ticket.action.add_user", "label": "Adicionar usuario", "desc": "Adicionar usuarios ao ticket."},
            {"key": "ticket.action.remove_user", "label": "Remover usuario", "desc": "Remover usuarios do ticket."},
            {"key": "ticket.action.transfer", "label": "Transferir", "desc": "Transferir ticket para outro usuario."},
            {"key": "ticket.action.notify", "label": "Notificar", "desc": "Notificar usuario via DM."},
            {"key": "ticket.action.rename", "label": "Renomear", "desc": "Renomear canal do ticket."},
            {"key": "ticket.action.priority", "label": "Prioridade", "desc": "Definir prioridade do ticket."},
            {"key": "ticket.action.resolved", "label": "Resolvido", "desc": "Marcar ticket como resolvido."},
            {"key": "ticket.action.archive", "label": "Arquivar", "desc": "Arquivar ou desarquivar ticket."},
            {"key": "ticket.action.history", "label": "Historico", "desc": "Ver historico de tickets."},
            {"key": "ticket.action.transcript", "label": "Transcript", "desc": "Gerar transcript do ticket."},
            {"key": "ticket.action.notes", "label": "Notas", "desc": "Adicionar notas internas."},
            {"key": "ticket.action.payment", "label": "Pagamento", "desc": "Gerar pagamentos no ticket."},
            {"key": "ticket.action.call_manage", "label": "Calls", "desc": "Criar e gerenciar calls."},
            {"key": "ticket.action.call_approve", "label": "Aprovar call", "desc": "Aprovar solicitacoes de call."},
        ],
    },
    {
        "id": "boasvindas",
        "label": "Boas-vindas",
        "desc": "Mensagem e auto role.",
        "scopes": [
            {"key": "boasvindas.mensagem", "label": "Mensagem", "desc": "Editar mensagem de boas-vindas."},
            {"key": "boasvindas.autorole", "label": "Auto role", "desc": "Configurar cargo automatico."},
        ],
    },
    {
        "id": "acoes_auto",
        "label": "Acoes auto",
        "desc": "Repostagem, limpeza, mensagens e mais.",
        "scopes": [
            {"key": "acoes_auto.repostagem", "label": "Repostagem", "desc": "Configurar repostagem."},
            {"key": "acoes_auto.limpeza", "label": "Limpeza", "desc": "Configurar limpeza automatica."},
            {"key": "acoes_auto.mensagens", "label": "Mensagens", "desc": "Mensagens automaticas."},
            {"key": "acoes_auto.reacoes", "label": "Reacoes", "desc": "Configurar reacoes."},
            {"key": "acoes_auto.cont_membros", "label": "Contadores", "desc": "Contador de membros por cargo."},
            {"key": "acoes_auto.fechamento", "label": "Fechamento", "desc": "Fechamento automatico."},
        ],
    },
    {
        "id": "personalizacao",
        "label": "Personalizacao",
        "desc": "Alterar info e status do bot.",
        "scopes": [
            {"key": "personalizacao.info", "label": "Informacoes", "desc": "Editar nome/avatar/banner."},
            {"key": "personalizacao.status", "label": "Status", "desc": "Editar status do bot."},
        ],
    },
    {
        "id": "definicoes",
        "label": "Definicoes",
        "desc": "Canais, cargos, antifake e pagamentos.",
        "scopes": [
            {"key": "definicoes.canais", "label": "Canais", "desc": "Configurar canais."},
            {"key": "definicoes.cargos", "label": "Cargos", "desc": "Configurar cargos."},
            {"key": "definicoes.antifake", "label": "Anti fake", "desc": "Regras de antifake."},
            {"key": "definicoes.formas_pagamento", "label": "Pagamentos", "desc": "Formas de pagamento."},
            {"key": "definicoes.bancos_bloqueados", "label": "Bancos", "desc": "Bloqueio de bancos."},
        ],
    },
    {
        "id": "ecloud",
        "label": "daftCloud",
        "desc": "OAuth2 e integracoes daftCloud.",
        "scopes": [
            {"key": "ecloud.oauth", "label": "OAuth2", "desc": "Configurar OAuth2."},
            {"key": "ecloud.permissoes", "label": "Permissoes", "desc": "Cargo verificado e roles."},
            {"key": "ecloud.api", "label": "API", "desc": "Info e status da API."},
            {"key": "ecloud.mensagem", "label": "Mensagens", "desc": "Mensagens e personalizacao."},
            {"key": "ecloud.membros", "label": "Membros", "desc": "Recuperar membros."},
        ],
    },
    {
        "id": "giveaways",
        "label": "Giveaways",
        "desc": "Sorteios e configuracoes.",
        "scopes": [
            {"key": "giveaways.criar", "label": "Criar", "desc": "Criar novos sorteios."},
            {"key": "giveaways.listar", "label": "Listar", "desc": "Listar sorteios."},
            {"key": "giveaways.config", "label": "Configuracoes", "desc": "Padroes do sistema."},
            {"key": "giveaways.rascunhos", "label": "Rascunhos", "desc": "Gerenciar rascunhos."},
            {"key": "giveaways.acoes", "label": "Acoes", "desc": "Encerrar, cancelar, reroll."},
        ],
    },
    {
        "id": "protecao",
        "label": "Protecao",
        "desc": "Modulos e punicoes de protecao.",
        "scopes": [
            {"key": "protecao.global", "label": "Sistema", "desc": "Ativar/desativar sistema."},
            {"key": "protecao.imunidade", "label": "Imunidade", "desc": "Gerenciar imunidade."},
            {"key": "protecao.punicoes", "label": "Punicoes", "desc": "Punicao padrao."},
            {"key": "protecao.roles", "label": "Cargos", "desc": "Modulo de cargos."},
            {"key": "protecao.channels", "label": "Canais", "desc": "Modulo de canais."},
            {"key": "protecao.server", "label": "Servidor", "desc": "Modulo de servidor."},
            {"key": "protecao.permissions", "label": "Permissoes", "desc": "Modulo de permissoes."},
            {"key": "protecao.mentions", "label": "Mencoes", "desc": "Modulo de mencoes."},
            {"key": "protecao.bots", "label": "Bots", "desc": "Modulo de bots."},
            {"key": "protecao.webhooks", "label": "Webhooks", "desc": "Modulo de webhooks."},
            {"key": "protecao.member_roles", "label": "Atribuicao", "desc": "Modulo de atribuicao de cargos."},
        ],
    },
    {
        "id": "rendimentos",
        "label": "Rendimentos",
        "desc": "Relatorios e valores.",
        "scopes": [
            {"key": "rendimentos.panel", "label": "Painel", "desc": "Ver rendimentos."},
        ],
    },
    {
        "id": "mod",
        "label": "Moderacao",
        "desc": "Comandos de moderacao.",
        "scopes": [
            {"key": "mod.clsdm", "label": "ClsDM", "desc": "Limpar mensagens em DM."},
        ],
    },
]

def _can_manage_perms(user_id: Any) -> bool:
    return verificar_permissao(user_id, "perms.manage")


def _scope_prefix(scope_key: str) -> str:
    return str(scope_key).split(".", 1)[0]


def _blocked_systems(user_id: Any) -> Dict[str, str]:
    blocked: Dict[str, str] = {}
    for system in ("vendas", "ticket", "ecloud"):
        ok, reason = verificar_acesso_sistema(user_id, system)
        if not ok:
            blocked[system] = reason or f"Sistema {system} bloqueado."
    return blocked


def _filter_scopes(actor_id: Any, scopes: List[Dict[str, Any]], blocked: Dict[str, str]) -> Tuple[List[Dict[str, Any]], List[str]]:
    if not scopes:
        return [], []
    if not blocked:
        return [item for item in scopes if verificar_permissao(actor_id, item.get("key", ""))], []
    filtered: List[Dict[str, Any]] = []
    blocked_in_group: List[str] = []
    for item in scopes:
        prefix = _scope_prefix(item.get("key", ""))
        if prefix in blocked:
            blocked_in_group.append(prefix)
            continue
        if not verificar_permissao(actor_id, item.get("key", "")):
            continue
        filtered.append(item)
    return filtered, blocked_in_group


def _available_groups(actor_id: Any) -> Tuple[List[Dict[str, Any]], Dict[str, str], List[str]]:
    blocked = _blocked_systems(actor_id)
    available: List[Dict[str, Any]] = []
    hidden: List[str] = []
    for group in PERM_GROUPS:
        scopes = group.get("scopes", []) if isinstance(group.get("scopes", []), list) else []
        filtered, _ = _filter_scopes(actor_id, scopes, blocked)
        if filtered:
            available.append(group)
        else:
            hidden.append(group.get("label", group.get("id", "grupo")))
    return available, blocked, hidden


def _group_by_id(group_id: str) -> Optional[Dict[str, Any]]:
    for group in PERM_GROUPS:
        if group["id"] == group_id:
            return group
    return None


def _format_list(values: List[str], limit: int = 12) -> str:
    if not values:
        return "(vazio)"
    if len(values) <= limit:
        return ", ".join(values)
    return ", ".join(values[:limit]) + f" (+{len(values) - limit})"


def _summary_line(user_id: str, entry: Dict[str, Any]) -> str:
    allow = entry.get("allow", []) if isinstance(entry.get("allow", []), list) else []
    deny = entry.get("deny", []) if isinstance(entry.get("deny", []), list) else []
    mode = "total" if "*" in allow else "custom"
    return f"<@{user_id}> | {mode} | allow={len(allow)} deny={len(deny)}"


def _render_main_panel() -> Tuple[disnake.Embed, List[disnake.ui.Button]]:
    perms = load_perms_db()
    users = perms.get("users", {}) if isinstance(perms.get("users", {}), dict) else {}

    lines = [
        _summary_line(user_id, entry)
        for user_id, entry in users.items()
        if isinstance(entry, dict)
    ]
    if not lines:
        lines = ["Nenhum usuario configurado."]

    embed = disnake.Embed(
        title="Permissoes do bot",
        description="\n".join(lines),
        color=disnake.Color.dark_theme(),
    )
    embed.set_footer(text="Use os botoes abaixo para gerenciar.")

    components = [
        disnake.ui.Button(style=disnake.ButtonStyle.green, label="Adicionar", emoji=mais2, custom_id="PermsMainAdd"),  # noqa: F403
        disnake.ui.Button(style=disnake.ButtonStyle.blurple, label="Editar", emoji=editar, custom_id="PermsMainEdit"),  # noqa: F403
        disnake.ui.Button(style=disnake.ButtonStyle.danger, label="Remover", emoji=apagar, custom_id="PermsMainRemove"),  # noqa: F403
    ]
    return embed, components


def _render_user_panel(actor_id: Any, user_id: str) -> Tuple[disnake.Embed, List[disnake.ui.UIComponent]]:
    perms = load_perms_db()
    users = perms.get("users", {}) if isinstance(perms.get("users", {}), dict) else {}
    entry = users.get(str(user_id), {"allow": [], "deny": []})

    allow = entry.get("allow", []) if isinstance(entry.get("allow", []), list) else []
    deny = entry.get("deny", []) if isinstance(entry.get("deny", []), list) else []

    available_groups, blocked, hidden = _available_groups(actor_id)
    options = [
        disnake.SelectOption(label=group["label"], value=group["id"], description=group.get("desc", "")[:90])
        for group in available_groups
    ]
    if not options:
        options = [
            disnake.SelectOption(
                label="Nenhum grupo disponivel",
                value="__none__",
                description="Sem modulos acessiveis para editar.",
            )
        ]

    blocked_note = ""
    if blocked:
        blocked_note = "\nBloqueios: " + " | ".join(sorted(blocked.values()))
    hidden_note = ""
    if hidden:
        hidden_note = "\nGrupos ocultos: " + ", ".join(sorted(hidden))
    limit_note = ""
    if len(available_groups) > 25:
        limit_note = f"\nMostrando 25 de {len(available_groups)} grupos."

    description = (
        f"Usuario: <@{user_id}>\n\n"
        f"Allow: {_format_list(allow)}\n"
        f"Deny: {_format_list(deny)}"
        f"{blocked_note}{hidden_note}{limit_note}"
    )

    embed = disnake.Embed(
        title="Permissoes do usuario",
        description=description,
        color=disnake.Color.dark_theme(),
    )

    group_select = disnake.ui.StringSelect(
        placeholder="Selecionar grupo para editar",
        custom_id=f"PermsGroupSelect:{user_id}",
        options=options[:25],
        disabled=options[0].value == "__none__",
    )

    components: List[disnake.ui.UIComponent] = [
        disnake.ui.ActionRow(group_select),
        disnake.ui.ActionRow(
            disnake.ui.Button(style=disnake.ButtonStyle.success, label="Acesso total", emoji=positivo, custom_id=f"PermsUserAll:{user_id}"),  # noqa: F403
            disnake.ui.Button(style=disnake.ButtonStyle.secondary, label="Limpar", emoji=apagar, custom_id=f"PermsUserClear:{user_id}"),  # noqa: F403
            disnake.ui.Button(style=disnake.ButtonStyle.primary, label="Editar avancado", emoji=config2, custom_id=f"PermsUserAdvanced:{user_id}"),  # noqa: F403
        ),
        disnake.ui.ActionRow(
            disnake.ui.Button(style=disnake.ButtonStyle.danger, label="Remover usuario", emoji=apagar, custom_id=f"PermsUserRemove:{user_id}"),  # noqa: F403
            disnake.ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id="PermsMain"),  # noqa: F403
        ),
    ]

    return embed, components


def _render_group_panel(actor_id: Any, user_id: str, group_id: str) -> Tuple[disnake.Embed, List[disnake.ui.UIComponent]]:
    perms = load_perms_db()
    users = perms.get("users", {}) if isinstance(perms.get("users", {}), dict) else {}
    entry = users.get(str(user_id), {"allow": [], "deny": []})
    allow = entry.get("allow", []) if isinstance(entry.get("allow", []), list) else []
    deny = entry.get("deny", []) if isinstance(entry.get("deny", []), list) else []

    group = _group_by_id(group_id)
    scopes_raw = group.get("scopes", []) if group else []
    blocked = _blocked_systems(actor_id)
    scopes, blocked_in_group = _filter_scopes(actor_id, scopes_raw, blocked)
    scope_keys = [item["key"] for item in scopes]

    allow_options = [
        disnake.SelectOption(
            label=item["label"],
            value=item["key"],
            description=item.get("desc", "")[:90],
            default=item["key"] in allow,
        )
        for item in scopes
    ]

    deny_options = [
        disnake.SelectOption(
            label=item["label"],
            value=item["key"],
            description=item.get("desc", "")[:90],
            default=item["key"] in deny,
        )
        for item in scopes
    ]

    blocked_note = ""
    if blocked_in_group:
        systems = sorted(set(blocked_in_group))
        reasons = [blocked.get(system) for system in systems if blocked.get(system)]
        if reasons:
            blocked_note = "\nBloqueios: " + " | ".join(reasons)

    limit_note = ""
    if len(scopes) > 25:
        limit_note = f"\nMostrando 25 de {len(scopes)} permissoes."
    empty_note = ""
    if not scopes:
        empty_note = "\nNenhuma permissao disponivel para este grupo com os bloqueios atuais."

    embed = disnake.Embed(
        title=f"Grupo: {group['label'] if group else group_id}",
        description=(
            f"Usuario: <@{user_id}>\n"
            f"Scopes: {', '.join(scope_keys) if scope_keys else '(nenhum)'}"
            f"{blocked_note}{limit_note}{empty_note}"
        ),
        color=disnake.Color.dark_theme(),
    )

    if not scopes:
        components = [
            disnake.ui.ActionRow(
                disnake.ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id=f"PermsUserBack:{user_id}"),  # noqa: F403
            ),
        ]
        return embed, components

    components: List[disnake.ui.UIComponent] = [
        disnake.ui.ActionRow(
            disnake.ui.StringSelect(
                placeholder="Permitir",
                custom_id=f"PermsAllow:{user_id}:{group_id}",
                options=allow_options[:25],
                min_values=0,
                max_values=min(len(allow_options), 25) if allow_options else 1,
                disabled=not bool(allow_options),
            )
        ),
        disnake.ui.ActionRow(
            disnake.ui.StringSelect(
                placeholder="Negar",
                custom_id=f"PermsDeny:{user_id}:{group_id}",
                options=deny_options[:25],
                min_values=0,
                max_values=min(len(deny_options), 25) if deny_options else 1,
                disabled=not bool(deny_options),
            )
        ),
        disnake.ui.ActionRow(
            disnake.ui.Button(style=disnake.ButtonStyle.secondary, label="Voltar", emoji=voltar, custom_id=f"PermsUserBack:{user_id}"),  # noqa: F403
        ),
    ]

    return embed, components


def _set_group_scopes(entry: Dict[str, Any], scope_keys: List[str], selected: List[str], target: str) -> None:
    allow = set(entry.get("allow", []) if isinstance(entry.get("allow", []), list) else [])
    deny = set(entry.get("deny", []) if isinstance(entry.get("deny", []), list) else [])
    group_set = set(scope_keys)
    selected_set = set(selected)

    if target == "allow":
        allow -= group_set
        allow |= selected_set
        deny -= selected_set
    else:
        deny -= group_set
        deny |= selected_set
        allow -= selected_set

    entry["allow"] = sorted(allow)
    entry["deny"] = sorted(deny)


def _parse_scopes(text: str) -> List[str]:
    if not text:
        return []
    raw = text.replace(",", "\n").splitlines()
    scopes = []
    for value in raw:
        scope = value.strip()
        if scope and scope not in scopes:
            scopes.append(scope)
    return scopes


class PermsAdvancedModal(disnake.ui.Modal):
    def __init__(self, user_id: str):
        self.user_id = user_id
        perms = load_perms_db()
        users = perms.get("users", {}) if isinstance(perms.get("users", {}), dict) else {}
        entry = users.get(str(user_id), {"allow": [], "deny": []})
        allow = entry.get("allow", []) if isinstance(entry.get("allow", []), list) else []
        deny = entry.get("deny", []) if isinstance(entry.get("deny", []), list) else []

        components = [
            disnake.ui.TextInput(
                label="Allow (1 por linha)",
                custom_id="allow",
                style=disnake.TextInputStyle.paragraph,
                required=False,
                value="\n".join(allow),
            ),
            disnake.ui.TextInput(
                label="Deny (1 por linha)",
                custom_id="deny",
                style=disnake.TextInputStyle.paragraph,
                required=False,
                value="\n".join(deny),
            ),
        ]
        super().__init__(title="Editar permissoes", components=components)

    async def callback(self, inter: disnake.ModalInteraction):
        with audit_context(
            inter=inter,
            source="panel.perms",
            extra={"modal": "PermsAdvancedModal", "target_user": str(self.user_id)},
        ):
            if not _can_manage_perms(inter.user.id):
                return await inter.response.send_message(f"{negativo} Sem permissao.", ephemeral=True)  # noqa: F403

            allow = _parse_scopes(inter.text_values.get("allow", ""))
            deny = _parse_scopes(inter.text_values.get("deny", ""))

            perms = load_perms_db()
            users = perms.get("users", {}) if isinstance(perms.get("users", {}), dict) else {}
            entry = users.get(str(self.user_id), {"allow": [], "deny": []})
            entry["allow"] = allow
            entry["deny"] = deny
            users[str(self.user_id)] = entry
            perms["users"] = users
            save_perms_db(perms)

            embed, components = _render_user_panel(inter.user.id, self.user_id)
            await inter.response.edit_message(embed=embed, components=components)


class PermsCommand(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.slash_command()
    async def perms(self, inter: disnake.ApplicationCommandInteraction):
        """Use to manage the permissions"""
        await inter.response.defer(ephemeral=True)

        if not _can_manage_perms(inter.user.id):
            return await inter.followup.send(f"{negativo} Sem permissao.", ephemeral=True)  # noqa: F403

        embed, components = _render_main_panel()
        await inter.followup.send(embed=embed, components=components, ephemeral=True)

    @commands.Cog.listener("on_button_click")
    async def perms_buttons(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id
        with audit_context(inter=inter, source="panel.perms", extra={"custom_id": cid}):
            if not _can_manage_perms(inter.user.id):
                return

            if cid == "PermsMain":
                embed, components = _render_main_panel()
                return await inter.response.edit_message(embed=embed, components=components)

            if cid == "PermsMainAdd":
                select = disnake.ui.UserSelect(
                    custom_id="PermsSelectAdd",
                    placeholder="Selecionar usuario",
                    min_values=1,
                    max_values=1,
                )
                return await inter.response.edit_message(components=select)

            if cid == "PermsMainEdit":
                select = disnake.ui.UserSelect(
                    custom_id="PermsSelectEdit",
                    placeholder="Selecionar usuario",
                    min_values=1,
                    max_values=1,
                )
                return await inter.response.edit_message(components=select)

            if cid == "PermsMainRemove":
                select = disnake.ui.UserSelect(
                    custom_id="PermsSelectRemove",
                    placeholder="Selecionar usuario",
                    min_values=1,
                    max_values=1,
                )
                return await inter.response.edit_message(components=select)

            if cid.startswith("PermsUserAll:"):
                user_id = cid.split(":", 1)[1]
                perms = load_perms_db()
                users = perms.get("users", {}) if isinstance(perms.get("users", {}), dict) else {}
                entry = users.get(str(user_id), {"allow": [], "deny": []})
                entry["allow"] = ["*"]
                entry["deny"] = []
                users[str(user_id)] = entry
                perms["users"] = users
                save_perms_db(perms)
                embed, components = _render_user_panel(inter.user.id, user_id)
                return await inter.response.edit_message(embed=embed, components=components)

            if cid.startswith("PermsUserClear:"):
                user_id = cid.split(":", 1)[1]
                perms = load_perms_db()
                users = perms.get("users", {}) if isinstance(perms.get("users", {}), dict) else {}
                entry = users.get(str(user_id), {"allow": [], "deny": []})
                entry["allow"] = []
                entry["deny"] = []
                users[str(user_id)] = entry
                perms["users"] = users
                save_perms_db(perms)
                embed, components = _render_user_panel(inter.user.id, user_id)
                return await inter.response.edit_message(embed=embed, components=components)

            if cid.startswith("PermsUserAdvanced:"):
                user_id = cid.split(":", 1)[1]
                return await inter.response.send_modal(PermsAdvancedModal(user_id))

            if cid.startswith("PermsUserRemove:"):
                user_id = cid.split(":", 1)[1]
                perms = load_perms_db()
                users = perms.get("users", {}) if isinstance(perms.get("users", {}), dict) else {}
                users.pop(str(user_id), None)
                perms["users"] = users
                save_perms_db(perms)
                embed, components = _render_main_panel()
                return await inter.response.edit_message(embed=embed, components=components)

            if cid.startswith("PermsUserBack:"):
                user_id = cid.split(":", 1)[1]
                embed, components = _render_user_panel(inter.user.id, user_id)
                return await inter.response.edit_message(embed=embed, components=components)

    @commands.Cog.listener("on_dropdown")
    async def perms_dropdown(self, inter: disnake.MessageInteraction):
        cid = inter.component.custom_id
        with audit_context(inter=inter, source="panel.perms", extra={"custom_id": cid}):
            if not _can_manage_perms(inter.user.id):
                return

            if cid == "PermsSelectAdd":
                user_id = inter.values[0]
                perms = load_perms_db()
                users = perms.get("users", {}) if isinstance(perms.get("users", {}), dict) else {}
                if str(user_id) not in users:
                    users[str(user_id)] = {"allow": ["*"], "deny": []}
                    perms["users"] = users
                    save_perms_db(perms)
                embed, components = _render_user_panel(inter.user.id, str(user_id))
                return await inter.response.edit_message(embed=embed, components=components)

            if cid == "PermsSelectEdit":
                user_id = inter.values[0]
                embed, components = _render_user_panel(inter.user.id, str(user_id))
                return await inter.response.edit_message(embed=embed, components=components)

            if cid == "PermsSelectRemove":
                user_id = inter.values[0]
                perms = load_perms_db()
                users = perms.get("users", {}) if isinstance(perms.get("users", {}), dict) else {}
                users.pop(str(user_id), None)
                perms["users"] = users
                save_perms_db(perms)
                embed, components = _render_main_panel()
                return await inter.response.edit_message(embed=embed, components=components)

            if cid.startswith("PermsGroupSelect:"):
                user_id = cid.split(":", 1)[1]
                group_id = inter.values[0]
                if group_id == "__none__":
                    return
                embed, components = _render_group_panel(inter.user.id, user_id, group_id)
                return await inter.response.edit_message(embed=embed, components=components)

            if cid.startswith("PermsAllow:") or cid.startswith("PermsDeny:"):
                parts = cid.split(":")
                if len(parts) < 3:
                    return
                action = parts[0]
                user_id = parts[1]
                group_id = parts[2]

                group = _group_by_id(group_id)
                if not group:
                    return

                scopes_raw = group.get("scopes", []) if isinstance(group.get("scopes", []), list) else []
                scopes, _ = _filter_scopes(inter.user.id, scopes_raw, _blocked_systems(inter.user.id))
                scope_keys = [item["key"] for item in scopes]
                if not scope_keys:
                    embed, components = _render_group_panel(inter.user.id, user_id, group_id)
                    return await inter.response.edit_message(embed=embed, components=components)
                selected = [item for item in inter.values if item in scope_keys]

                perms = load_perms_db()
                users = perms.get("users", {}) if isinstance(perms.get("users", {}), dict) else {}
                entry = users.get(str(user_id), {"allow": [], "deny": []})

                _set_group_scopes(entry, scope_keys, selected, "allow" if action == "PermsAllow" else "deny")

                users[str(user_id)] = entry
                perms["users"] = users
                save_perms_db(perms)

                embed, components = _render_group_panel(inter.user.id, user_id, group_id)
                return await inter.response.edit_message(embed=embed, components=components)


def setup(bot: commands.Bot):
    bot.add_cog(PermsCommand(bot))
