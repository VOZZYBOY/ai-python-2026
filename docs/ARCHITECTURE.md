# Устройство сервиса

[К проекту](../README.md) · [Надёжность](LAB_4.md)

## Поток данных

```mermaid
flowchart LR
  A[JSONL или HTTP] --> B[Проверка Submission]
  B --> C[(SQLite)]
  C --> D[Очередь asyncio]
  D --> E[ML или заглушка]
  E --> F[Проверка ответа]
  F --> G[AnalysisReport]
  G --> H[Преподаватель]
  H --> I[TeacherDecision]
  J[Обучение и MLflow] -->|model.json| E
```

Импорт использует тот же parser, что и API. Входные версии неизменяемы. При постановке фиксируются кандидаты, хеш конфигурации и ссылка на запуск модели. Обучение вынесено в отдельный процесс. Во время анализа локальный адаптер использует JSON с весами, словарём IDF и порогами. Связь с MLflow для вывода модели не требуется.

## Таблицы SQLite

| Таблица | Ключ | Связи и поля |
|---|---|---|
| submissions | id | fingerprint, исходный JSON raw, владелец и задание |
| jobs | job_id | submission_id → submissions, уникальный idempotency_key, submission_hash, analyzer_id, config_hash, status, attempt_no, created_at, updated_at, error_code, refs, model_version, run_id |
| attempts | job_id и attempt_no | job_id → jobs, начало, завершение, длительность, статус и ошибка |
| reports | report_id | job_id → jobs уникален, body содержит AnalysisReport |
| decisions | decision_id | report_id → reports, teacher_id, outcome, rationale, feedback, created_at |

Одной сдаче соответствуют несколько заданий анализа. Каждое задание допускает несколько попыток и максимум один отчёт. Для отчёта допустимы ноль или несколько решений. [SQL и транзакции](../src/labcheck/store.py).

## Состояния задания

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> running
  queued --> cancelled
  queued --> failed: изменена конфигурация при восстановлении
  running --> queued: временный сбой или прерывание
  running --> succeeded: отчёт и статус записаны
  running --> failed: постоянная ошибка
  running --> timed_out: лимит попыток
  running --> cancelled
```

Состояние queued включает ожидание следующей попытки. На время задержки исполнитель удерживает свой слот. При изменении настроек незавершённая работа помечается configuration_changed. Если ёмкость очереди уменьшили, лишние восстановленные задания получают recovery_capacity. Повтор с новым ключом сохраняет старую историю. Статус succeeded означает, что отчёт записан. При fallback дополнительно проверяются processing_error и фактический analyzer_id.

## Как заменить модель

Переменная LAB_MODEL указывает на совместимый JSON. По умолчанию читается results/model.json. Артефакт содержит версию ml-1.0, схему pair-v1, параметры логистической регрессии, IDF и хеши. Контрольная сумма выявляет изменение файла, для подтверждения доверенного происхождения её недостаточно.

Для другого адаптера передайте в create_app словарь adapters с ключом ml и фабрикой. Метод analyze получает Submission и Context, возвращает AnalysisReport. Примеры синхронной и асинхронной реализаций есть в [тестах отказов](../tests/test_reliability.py). Для нового правила проверки декларации см. [тест расширения](../tests/test_analysis.py).
