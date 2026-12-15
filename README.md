# LabCheck · Анализ лабораторных работ

**AI и MLOps · Основной уровень · Python 3.11**

Сервис принимает версии работ и показывает преподавателю основания для ручной проверки. Присланный код обрабатывается как текст. Все примеры синтетические.

## ЛР 1 · Приём работ

Выполняйте команды из корня проекта. Для Windows команда активации окружения — `.venv\Scripts\activate`.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt .
labcheck import data/mixed.jsonl --manifest manifest.json
labcheck inspect data/submissions.jsonl --analyzer template
labcheck inspect data/submissions.jsonl --analyzer stub
python -m unittest discover -v
```

Смешанный файл даёт две принятые записи, один дубликат и две ошибки. [Отчёт по ЛР 1](docs/LAB_1.md) · [Использование ИИ](AI_USAGE.md)

## ЛР 2 · Обучение и эксперимент

```bash
python scripts/restore_run.py
mlflow ui --backend-store-uri ./mlruns --host 127.0.0.1 --port 5001
```

Откройте [эксперимент LabCheck](http://127.0.0.1:5001/#/experiments/281814414040606606). Восстановите исходный запуск до переобучения, пока файлы в results соответствуют снимку. Для нового запуска в отдельной копии проекта выполните следующие команды.

```bash
python scripts/corpus.py
python scripts/experiment.py
python scripts/bench_features.py
```

Каждое обучение создаёт свой run_id и обновляет модель, прогнозы и метрики. [Отчёт по ЛР 2](docs/LAB_2.md)

## ЛР 3 · FastAPI и SQLite

В первом терминале запустите MLflow по инструкции выше. Во втором активируйте то же окружение и запустите один процесс API.

```bash
export LAB_USERS="$(python scripts/users.py)"
export LAB_DB="$PWD/labcheck.sqlite"
uvicorn labcheck.api:create_app --factory --host 127.0.0.1 --port 8000 --workers 1
```

[Интерфейс API](http://127.0.0.1:8000/docs) · [Отчёт по ЛР 3](docs/LAB_3.md). Для локальной проверки заголовок Authorization имеет вид Bearer и через пробел ключ из LAB_USERS соответствующей роли. Ключи создаются при запуске. Без конфигурации пользователи не авторизованы.
