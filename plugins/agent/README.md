# laragent

Агентский цикл поверх порта модели. Цель — сделать харнесс **одним из
адаптеров**, а не средой, в которой живёт агент.

## Что есть сейчас

- `laragent.ports` — `IModelGateway`, `Message`, `ToolSpec`, `ToolCall`,
  `Usage`, `Completion`. Аргументы инструментов здесь уже словарь: строку
  JSON разбирает адаптер.
- `laragent.gateways.openai_http` — адаптер OpenAI-совместимого эндпоинта
  (проверен на `api.deepseek.com`): разбор `tool_calls`, `usage` с
  `prompt_cache_hit_tokens`, `reasoning_content`, ошибки с кодом.

## Договорное ограничение

Разрешена **только** модель `deepseek-flash`: по договору ключи резолвят её.
Адаптер отказывается работать с другим именем модели до сетевого запроса
(`ModelNotAllowedError`), обойти можно лишь явным `allow_any_model=True` —
и это должно быть осознанным решением, а не настройкой по умолчанию.

## Цикл

`AgentLoop` выполняет турн: отправляет историю с инструментами, исполняет
`tool_calls` (в том числе параллельные — одним запросом), обрезает результаты
и повторяет, пока модель не ответит без вызовов или не кончится бюджет.

```python
from laragent import AgentLoop, Message, make_core_tools
from laragent.gateways.openai_http import OpenAIHTTPGateway

loop = AgentLoop(OpenAIHTTPGateway(api_key=key), make_core_tools(root))
result = await loop.run([Message(role="user", content="создай a.txt и прочитай его")])
```

Проверено на живой модели: турн с двумя вызовами (`write` + `bash`) завершился
за 2 шага, `usage` = 1004 prompt / 384 cached / 137 completion.

Правила цикла: `max_tokens` ≥ 1024; пустой `content` при `stop` — валидный
ответ; ретраи только для 429/5xx; инструмент, упавший с ошибкой, возвращает
её модели как результат, а не роняет турн; вывод инструмента обрезается
(`tool_limit`, по умолчанию 4000 символов).

## Ограничения

- Стриминг пока не используется: `stream=False`, `usage` берётся из ответа.
- Отмена турна — на уровне таймаута инструментов и будущего `cancel`.
- Покрытие тестами плагины не считают (`--cov` настроен на `larstore`/`eta`),
  но тесты входят в общий прогон `make check`.
