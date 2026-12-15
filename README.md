# LabCheck · Анализ лабораторных работ

**AI и MLOps · Основной уровень · Python 3.11**

Сервис принимает версии работ и показывает преподавателю основания для ручной проверки. Присланный код обрабатывается как текст. Все примеры синтетические.

## ЛР 1 · Приём работ

Выполняйте команды из корня проекта. Для Windows команда активации окружения — `.venv\Scripts\activate`.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install .
labcheck import data/mixed.jsonl --manifest manifest.json
labcheck inspect data/submissions.jsonl --analyzer template
labcheck inspect data/submissions.jsonl --analyzer stub
python -m unittest discover -v
```

Смешанный файл даёт две принятые записи, один дубликат и две ошибки. [Отчёт по ЛР 1](docs/LAB_1.md) · [Использование ИИ](AI_USAGE.md)
