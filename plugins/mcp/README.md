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

Для dsh: добавить сервер в `mcpServers` профиля/оверлея (`command` =
`larstore-mcp`, переменные окружения — как выше).
