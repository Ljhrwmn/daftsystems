# panel-api

API externa para os comandos /panel, /perms e /auditoria.
Setup pensado para crescer com novos modulos em um unico arquivo dentro de `panel_api/modules/`.

## Estrutura
- `panel_api/app.py`: FastAPI app + auto-loader de modulos.
- `panel_api/core/`: auth, respostas padrao, loader, request id.
- `panel_api/modules/`: endpoints por modulo (auto-carregados).
- `panel_api/services/`: integracao com dados do bot.
- `AI_PROMPT.txt`: prompt pronto para gerar novos modulos.

## Requisitos
- Python 3.10+

## Instalar
```
pip install -r panel-api/requirements.txt
```

## Config
Defina a chave em `panel-api/config.json` ou via env `PANEL_API_KEY`.
Dica: copie `panel-api/config.example.json` para `panel-api/config.json`.
Exemplo de `config.json`:
```
{
  "api_key": "sua-chave-aqui",
  "allow_anonymous": false,
  "cors_origins": ["https://seu-painel.com"],
  "log_level": "INFO",
  "strict_modules": true
}
```

Variaveis opcionais:
- `PANEL_API_REPO_ROOT`: caminho do repo do bot.
- `PANEL_API_CORS_ORIGINS`: lista separada por virgula.
- `PANEL_API_STRICT_MODULES`: true/false.

## Rodar
```
uvicorn panel_api.app:app --host 0.0.0.0 --port 9797
```

## Modulos
- Qualquer arquivo `.py` em `panel_api/modules/` que nao comece com `_` e exponha `router = APIRouter(...)` sera carregado.
- Use `panel_api/modules/_template.py` como base.

## Endpoints iniciais
- `GET /panel` (stub)
- `POST /panel/actions` (stub)
- `GET /perms`
- `GET /perms/summary`
- `PUT /perms?replace=0|1`
- `POST /perms/users/add`
- `POST /perms/users/remove`
- `GET /auditoria/config`
- `PUT /auditoria/config?merge=0|1`
- `GET /auditoria/logs?limit=50&offset=0`
- `DELETE /auditoria/logs`
- `POST /auditoria/logs/test`

## Observacoes
- `/panel` esta como stub: implemente em `panel_api/modules/panel.py`.
- `/perms` e `/auditoria` ja tem endpoints basicos.
