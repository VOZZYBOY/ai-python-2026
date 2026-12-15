"""Одноразовая локальная конфигурация. Вывод передаётся процессу API через окружение."""

import json
import secrets

if __name__ == "__main__":
    users = [
        dict(role="student", id="student-01"),
        dict(role="student", id="student-02"),
        dict(role="teacher", id="teacher-01", assignments=["numbers"]),
    ]
    print(json.dumps({secrets.token_urlsafe(24): u for u in users}))
