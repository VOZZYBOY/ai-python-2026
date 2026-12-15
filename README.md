# LabCheck · Анализ лабораторных работ

**AI и MLOps · Вариант ML · Основной уровень · Релиз 1.0**

Сервис принимает версии работ, ищет сходство и показывает преподавателю основания для ручной проверки. Присланный код обрабатывается как текст. Все примеры синтетические.

[Открыть отчёты с графиками](LabCheck.html) · [Сценарий защиты](docs/DEFENSE.md) · [Декларация ИИ](AI_USAGE.md)

| Лабораторная | Содержание | Результаты |
|---|---|---|
| [01 · Приём и расширяемость](docs/LAB_1.md) | Валидация, реестр, базовые анализаторы | [Манифест корпуса](results/corpus_manifest.json) |
| [02 · Сходство и оценка](docs/LAB_2.md) | Триграммы, TF-IDF, логистическая регрессия | [Метрики](results/metrics.json) · [Профиль](results/scaling.json) |
| [03 · Выполнение и состояние](docs/LAB_3.md) | Ограниченная очередь, FastAPI и SQLite | [Параллельная обработка](results/jobs.json) |
| [04 · Надёжность и релиз](docs/LAB_4.md) | Восстановление, отчёт и решение преподавателя | [Демонстрация](results/demo.txt) · [Проверка качества](results/regression.json) |

## Быстрый запуск

Из корня распакованного проекта выполните команды для Python 3.11. На первой установке потребуется доступ к пакетам или готовый кеш. Для Windows активация окружения выполняется командой `.venv\Scripts\activate`.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt dist/labcheck-1.0.0-py3-none-any.whl
python scripts/demo.py --example
python -m unittest discover -v
```

Демонстрация запускает локальный HTTP-сервер на свободном порту с временной БД, отправляет две работы, показывает основания и два учебных решения. Процесс останавливается автоматически. Для самостоятельного ввода решения уберите --example. Если меняете исходный код, установите проект командой `python -m pip install -e .`.

## ЛР 1 · Приём работ

```bash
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

## ЛР 4 · Проверка релиза

```bash
python scripts/demo.py --example --db demo.sqlite
LAB_DB=demo.sqlite python scripts/diagnostics.py
python scripts/regression.py
```

При повторе укажите другое имя файла БД. Демонстрация не перезаписывает существующий файл. LAB_MODEL задаёт путь к совместимому JSON-артефакту. Для автономного режима в POST /submissions/{id}/analysis доступны baseline, stub и локальный ml. Подключение к облачным сервисам не требуется.

[Схема данных и статусы](docs/ARCHITECTURE.md) · [Ограничения](docs/LIMITATIONS.md) · [Проверка установки](docs/REPRODUCIBILITY.md) · [Отчёт по ЛР 4](docs/LAB_4.md)

## История сдачи

Проект общий для всех четырёх работ. Архив поставляется с файлом history.bundle. Чтобы посмотреть историю и получить любой этап, выполните команды из каталога с этим файлом.

```bash
git clone history.bundle labcheck-history
cd labcheck-history
git tag --list
git log --oneline --decorate
git switch --detach lab-2
```

Метки lab-1-stage-a … lab-4-stage-a обозначают промежуточные версии, lab-1 … lab-4 — итоговые. Последний тег release-1.0 указывает на полный комплект. Каждый итоговый тег содержит свой README, декларацию ИИ и накопленные отчёты.
