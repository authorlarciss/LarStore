# larstore-mcp

MCP-сервер над [LarStore](https://github.com/authorlarciss/LarStore): агент сам
ведёт свою память — пишет турны, выжимки, пины и привязки, не спрашивая
харнесс.

## Инструменты

| Инструмент | Что делает |
|---|---|
| `context_build` | собрать контекст сессии (промпт + `frame_id`) |
| `turn_add` | записать турн (идемпотентно по `request_id`) |
| `note` | заменить выжимку турна своей версией |
| `pin_add` | добавить пин |
| `attach` | привязать/отвязать выжимку перед сообщением |
| `summary_make` | собрать промпт для выжимки диапазона |

Агент **не передаёт** `turn_id`, `covers`, `seq` — их назначает хранилище.
Lease сервер берёт сам; повтор вызова с тем же `request_id` безопасен.

## Запуск

```bash
pip install larstore-mcp
LARSTORE_ROOT=~/.local/share/lar \
LARSTORE_SESSION=s_abc \
LARSTORE_CLIENT=agent-1 \
larstore-mcp
```

## Подключение к dsh (проверено)

dsh принимает MCP-серверы в `session/new` (ACP). `command` — **абсолютный
путь**, окружение — список пар `{name, value}`:

```json
{
  "jsonrpc": "2.0", "id": 2, "method": "session/new",
  "params": {
    "cwd": "/tmp",
    "mcpServers": [{
      "name": "larstore",
      "command": "/abs/path/.venv/bin/larstore-mcp",
      "args": [],
      "env": [
        {"name": "LARSTORE_ROOT", "value": "/home/me/.local/share/lar"},
        {"name": "LARSTORE_CLIENT", "value": "dsh"},
        {"name": "LARSTORE_SESSION", "value": "s_abc"}
      ]
    }]
  }
}
```

Агент увидит инструменты как `mcp__larstore__turn_add` и т.д. Проверено на
dsh 0.8.x: турн пишется, fallback-выжимка создаётся, `context_build`
возвращает `frame_id`.

> Через профиль MCP-менеджер не монтируется: `@deepseek-ai/dsh-mcp-manager`
> не объявляет `dsh.bundle`, а `--patch` умеет только менять существующие
> строки. Поэтому путь один — `mcpServers` в `session/new` (то же делает
> HermesLar).
