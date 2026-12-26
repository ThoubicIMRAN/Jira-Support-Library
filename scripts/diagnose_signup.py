"""Run the self-registration form once and print the messages it shows.

Use this when the signup test fails on your machine:

    python scripts/diagnose_signup.py

It does not change any settings. It only creates a test account with a random email
address, using the same steps as tests/test_app_smoke.py, and reports what happened.
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("APP_SECRET_KEY", "diagnose-signup-only-0123456789abcdefghij")

from streamlit.testing.v1 import AppTest  # noqa: E402

import views.login as login_view  # noqa: E402
from database import SessionLocal, User, init_db  # noqa: E402
from sqlalchemy import select  # noqa: E402

PASSWORD = "Diagnose#Signup2026"


def main() -> int:
    init_db()
    login_view.ALLOW_SELF_REGISTRATION = True
    from services.security_policy import OAUTH_ALLOWED_DOMAINS

    domain = OAUTH_ALLOWED_DOMAINS[0] if OAUTH_ALLOWED_DOMAINS else "example.com"
    email = f"diag.{uuid.uuid4().hex[:8]}@{domain}"

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.query_params["mode"] = "signup"
    at.run()
    print("exceptions after opening the form:", [e.value for e in at.exception])
    print("fields:", [t.label for t in at.text_input])

    for box, value in zip(at.text_input, [email, "Diagnose User", PASSWORD, PASSWORD]):
        box.set_value(value)
    next(b for b in at.button if b.label == "Create account").click()
    at.run()

    print("exceptions after submit:", [e.value for e in at.exception])
    print("errors shown:", [e.value for e in at.error])
    print("warnings shown:", [w.value for w in at.warning])
    print("info shown:", [i.value for i in at.info])

    with SessionLocal() as db:
        created = db.scalar(select(User).where(User.email == email))
    print("user created:", created is not None, "| role:", created.role if created else None)
    return 0 if created is not None else 1


if __name__ == "__main__":
    raise SystemExit(main())
