#!/usr/bin/env python3
"""Пробник провайдера: шесть вопросов, от которых зависит дизайн цикла.

    python eta/probe_provider.py [--model deepseek-flash]

Читает ключ из `~/.dsh/.env` (DEEPSEEK_API_KEY), эндпоинт —
`https://api.deepseek.com`. Печатает таблицу фактов и сохраняет сырые ответы
в `eta/probe-out/` (каталог в .gitignore), чтобы по ним можно было писать тесты
адаптера `openai_http`.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

BASE = "https://api.deepseek.com"
ENV_FILE = pathlib.Path.home() / ".dsh" / ".env"
OUT = pathlib.Path("eta/probe-out")

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "Погода в городе",
            "parameters": {
                "type": "object",
                "properties": {"city": {"type": "string"}},
                "required": ["city"],
            },
        },
    }
]


def key() -> str:
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        if line.startswith("DEEPSEEK_API_KEY="):
            return line.split("=", 1)[1].strip().strip("\"'")
    raise SystemExit("DEEPSEEK_API_KEY не найден в ~/.dsh/.env")


def post(
    path: str, payload: dict[str, object], *, stream: bool = False
) -> tuple[int, dict[str, Any] | str, dict[str, str]]:
    data = json.dumps(payload).encode()
    request = urllib.request.Request(
        BASE + path,
        data=data,
        headers={
            "Authorization": f"Bearer {key()}",
            "Content-Type": "application/json",
        },
    )
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            raw = response.read().decode()
            headers = dict(response.headers)
            return response.status, raw if stream else json.loads(raw), headers
    except urllib.error.HTTPError as error:
        body = error.read().decode()
        return error.code, body, dict(error.headers)
    finally:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "timing.txt").write_text(
            f"{path} {time.monotonic() - started:.2f}s\n", encoding="utf-8"
        )


def save(name: str, payload: object) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def q1_tools(model: str) -> str:
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "Какая погода в Москве? Используй инструмент."}],
        "tools": TOOLS,
        "tool_choice": "auto",
        "max_tokens": 256,
    }
    status, body, _ = post("/chat/completions", payload)
    save("q1_tools", body)
    if status != 200 or not isinstance(body, dict):
        return f"HTTP {status}: {str(body)[:120]}"
    message = body["choices"][0]["message"]
    calls = message.get("tool_calls") or []
    if not calls:
        return "ответ без tool_calls (модель не позвала инструмент)"
    args = calls[0]["function"]["arguments"]
    return f"tool_calls={len(calls)}, arguments: {type(args).__name__}, ключи сообщения: {list(message)}"


def q2_parallel(model: str) -> str:
    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": "Узнай погоду в Москве и в Казани разом, вызови инструмент дважды.",
            }
        ],
        "tools": TOOLS,
        "tool_choice": "auto",
        "max_tokens": 256,
    }
    status, body, _ = post("/chat/completions", payload)
    save("q2_parallel", body)
    if status != 200 or not isinstance(body, dict):
        return f"HTTP {status}: {str(body)[:120]}"
    calls = body["choices"][0]["message"].get("tool_calls") or []
    return f"tool_calls в одном ответе: {len(calls)}"


def q3_stream(model: str) -> str:
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "Скажи ровно: проверка"}],
        "stream": True,
        "max_tokens": 32,
    }
    status, body, _ = post("/chat/completions", payload, stream=True)
    if status != 200 or not isinstance(body, str):
        return f"HTTP {status}: {str(body)[:120]}"
    chunks = [line for line in body.splitlines() if line.startswith("data: ")]
    gets_usage = any('"usage"' in line for line in chunks)
    deltas = sum(1 for line in chunks if '"content"' in line)
    return f"чанков {len(chunks)}, deltas {deltas}, usage в стриме: {'да' if gets_usage else 'нет'}"


def q4_cache(model: str) -> str:
    long_prefix = "Контекст для проверки кеша. " * 400
    messages: list[dict[str, object]] = [
        {"role": "system", "content": long_prefix},
        {"role": "user", "content": "Скажи одно слово: раз"},
    ]
    payload: dict[str, object] = {"model": model, "messages": messages, "max_tokens": 8}
    _, first, _ = post("/chat/completions", payload)
    messages[1]["content"] = "Скажи одно слово: два"
    _, second, _ = post("/chat/completions", payload)
    save("q4_cache", {"first": first, "second": second})
    if not isinstance(first, dict) or not isinstance(second, dict):
        return "ошибка запроса"
    usage1 = first.get("usage", {})
    usage2 = second.get("usage", {})
    return (
        f"usage1={usage1.get('prompt_tokens')}/hit={usage1.get('prompt_cache_hit_tokens')} "
        f"usage2={usage2.get('prompt_tokens')}/hit={usage2.get('prompt_cache_hit_tokens')} "
        f"(поля: {sorted(usage2)})"
    )


def q5_limits(model: str) -> str:
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "x"}],
        "max_tokens": 393217,
    }
    status, body, _ = post("/chat/completions", payload)
    save("q5_limits", body)
    return f"max_tokens=393217 → HTTP {status}: {str(body)[:160]}"


def q6_errors() -> str:
    status, body, headers = post(
        "/chat/completions",
        {"model": "no-such-model", "messages": [{"role": "user", "content": "x"}]},
    )
    save("q6_errors", body)
    retry = headers.get("Retry-After") or headers.get("retry-after")
    return f"неизвестная модель → HTTP {status}, Retry-After: {retry or 'нет'}; тело: {str(body)[:120]}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="deepseek-flash")
    args = parser.parse_args()
    os.chdir(pathlib.Path(__file__).resolve().parent.parent)

    print(f"модель: {args.model}\n")
    checks: list[tuple[str, Callable[[], str]]] = [
        ("1 tools", lambda: q1_tools(args.model)),
        ("2 параллельные вызовы", lambda: q2_parallel(args.model)),
        ("3 стриминг", lambda: q3_stream(args.model)),
        ("4 кеш и usage", lambda: q4_cache(args.model)),
        ("5 пределы", lambda: q5_limits(args.model)),
        ("6 ошибки", q6_errors),
    ]
    results: list[tuple[str, str]] = []
    for name, check in checks:
        try:
            result = check()
        except Exception as error:  # сеть/формат — показываем, но не падаем
            result = f"исключение: {error!r}"
        print(f"{name}: {result}")
        results.append((name, result))
    save("summary", results)
    print(f"\nсырые ответы: {OUT}/")


if __name__ == "__main__":
    main()
