# Changelog

All notable changes to LarStore are documented in this file.

Format based on [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/),
project adheres to [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-12-07

Первый стабильный выпуск: формат зафиксирован ADR 0011–0017, API публичный.

### Added

- **Выжимки диапазона** (`make_range_summary`): эфемерный прогон с инжекцией
  раннера, адресация снимком (`turn_id`, `line_hash`, `context_mode`,
  `frame_id`), склад `summaries/` вне сессий.
- **Привязки** (`attach_summary`, `lar attach --before/--detach`): записи лога;
  выжимка вставляется перед своим сообщением и может приходить из другой
  сессии.
- **CLI**: `summary list|show|make`, `attach`, флаг `--version`.
- **`build_context(..., summaries=...)`**: привязанные блоки в сборке.
- **`laragent`-независимый цикл не входит в 0.1.0** — см. ROADMAP.

### Changed

- `verify` дополнен: 1:1 выжимок в `dynamic`, запрет выжимок в `static`,
  чередование турнов, проверка привязок.
- `DynTurn.author` (`agent|fallback`): выжимка пишется при записи турна.
- Документация: README с рабочим примером, `lambda/ROADMAP.md`.

## [0.1.0a1] - 2026-12-07

Первая альфа: формат зафиксирован, API может меняться.

### Added

- `alpha`: DTO формата — `Session`, `Turn`, `DynTurn`, `Pin`, `Effect`, `Lease`,
  `LogRecord`; сериализация записей (`payloads`) и `verify`/`assemble`-типы.
- `delta`: файловое хранилище `$LAR_HOME` — манифесты, `log.jsonl` (O_APPEND +
  fsync), индекс SQLite, lease с перехватом, порты `IStore`/`IIndex`.
- `beta`: линия диалога, `add_turn` с fallback-выжимкой, `write_summary`
  (курсорный порт), `build_context` с окном, `verify` (11 проверок).
- `gamma`: CLI `lar` — `init`, `session`, `acquire`/`release`, `pin`,
  `turn add`, `note`, `line`, `context`, `verify`.
- ADR 0011–0017: формат, lease, сборка, выведенное состояние, пины в логе,
  выжимки и fallback, линия/снимки/привязки.

## [0.1.0] - 2026-12-07

### Added

- Проект создан форком BaseLar 0.8.0 (`make fork TARGET=larstore`).
- Нормативная спецификация модели — `lambda/MODEL.md`.
