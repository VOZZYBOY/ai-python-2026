"""Пример поверх настоящего HTTP. Временные ключи не выводятся и не пишутся на диск."""

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx


def demo(url, headers, example):
    student, peer, teacher = headers
    with httpx.Client(base_url=url, trust_env=False, timeout=5) as client:

        def request(method, path, h, body=None):
            r = client.request(method, path, json=body, headers=h)
            r.raise_for_status()
            return r.json()

        s, other, _ = map(
            json.loads, Path("data/submissions.jsonl").read_text().splitlines()
        )
        for data, h in [(other, peer), (s, student)]:
            request("POST", "/submissions", h, data)
        print(
            "1. Приняты две сдачи. Декларация первой работы:",
            s["ai_declaration"]["description"],
        )
        job = request(
            "POST",
            "/submissions/s01/analysis",
            student,
            dict(idempotency_key="demo-ml", analyzer_id="ml"),
        )
        for _ in range(200):
            state = request("GET", "/jobs/" + job["job_id"], student)
            if state["status"] not in ("queued", "running"):
                break
            time.sleep(0.05)
        if state["status"] != "succeeded":
            raise RuntimeError(state["status"])
        r = request("GET", "/submissions/s01/reports", teacher)[0]
        print(
            "2. Отчёт преподавателя. Анализатор",
            r["analyzer_id"],
            "· Проверка нужна:",
            r["review_required"],
        )
        print(json.dumps(r["similarity"], ensure_ascii=False, indent=2))
        path = "/reports/" + r["report_id"] + "/decisions"
        assert request("GET", path, teacher) == []
        if example:
            print("3. Демонстрация заранее заданных решений преподавателя")
            choices = [
                dict(
                    outcome="needs_clarification",
                    rationale="Совпадает структура цикла.",
                    feedback="Поясните выбор условия.",
                ),
                dict(
                    outcome="no_issue",
                    rationale="Получено пояснение к решению.",
                    feedback="Пояснение принято.",
                ),
            ]
        else:
            print("3. Введите решение преподавателя")
            choices = [
                dict(
                    outcome=input(
                        "no_issue / needs_clarification / policy_violation > "
                    ).strip(),
                    rationale=input("Внутреннее обоснование > "),
                    feedback=input("Комментарий студенту > "),
                )
            ]
        for choice in choices:
            request("POST", path, teacher, choice)
        print("4. Студент видит свой отчёт и опубликованную обратную связь")
        student_view = request("GET", "/submissions/s01/reports", student)
        assert "s02" not in json.dumps(student_view)
        print(
            json.dumps(student_view[0]["rubric_feedback"], ensure_ascii=False, indent=2)
        )
        for item in request("GET", path, student):
            print(item["outcome"], "·", item["feedback"])
        print("Готово. Решений в истории:", len(request("GET", path, teacher)))


def main():
    args = argparse.ArgumentParser()
    args.add_argument(
        "--example",
        action="store_true",
        help="Два заданных учебных решения вместо ручного ввода",
    )
    args.add_argument("--db", type=Path, help="Новый файл для сохранения демонстрации")
    options = args.parse_args()
    if options.db and options.db.exists():
        args.error("Выберите новый файл БД")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    users = {
        secrets.token_urlsafe(24): r
        for r in [
            dict(role="student", id="student-01"),
            dict(role="student", id="student-02"),
            dict(role="teacher", id="t1", assignments=["numbers"]),
        ]
    }
    with tempfile.TemporaryDirectory() as d:
        env = os.environ | dict(
            LAB_USERS=json.dumps(users),
            LAB_DB=str(options.db or Path(d) / "demo.sqlite"),
        )
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "labcheck.api:create_app",
                "--factory",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--no-access-log",
                "--log-level",
                "warning",
            ],
            env=env,
        )
        try:
            with httpx.Client(trust_env=False) as client:
                for _ in range(300):
                    if server.poll() is not None:
                        raise RuntimeError("API остановлен")
                    try:
                        if client.get(url + "/openapi.json").is_success:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(0.1)
                else:
                    raise TimeoutError("API не запустился")
            demo(
                url, [{"Authorization": "Bearer " + k} for k in users], options.example
            )
        finally:
            if server.poll() is None:
                server.terminate()
            server.wait(timeout=15)


if __name__ == "__main__":
    main()
