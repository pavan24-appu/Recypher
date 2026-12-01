"""Admin CLI: python -m app.cli {migrate|seed|create-reviewer|verify-audit}"""
from __future__ import annotations

import argparse
import getpass
import json
import sys

from sqlalchemy import text

from app.db import _session_factory, get_engine, run_migrations
from app.domain import Role
from app.models import User
from app.security.passwords import hash_password, password_policy_errors


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="recypher")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    sub.add_parser("seed")
    cr = sub.add_parser("create-reviewer")
    cr.add_argument("--email", required=True)
    cr.add_argument("--name", required=True)
    sub.add_parser("verify-audit")
    a = p.parse_args(argv)

    if a.cmd == "migrate":
        print(json.dumps({"applied": run_migrations()}))
    elif a.cmd == "seed":
        from app.seed import seed
        with _session_factory()() as db:
            res = seed(db)
            db.commit()
        print(json.dumps(res))
    elif a.cmd == "create-reviewer":
        pw = getpass.getpass("Password: ")
        errs = password_policy_errors(pw, a.email)
        if errs:
            print("\n".join(errs), file=sys.stderr)
            return 2
        with _session_factory()() as db:
            db.add(User(email=a.email.lower(), password_hash=hash_password(pw), role=Role.TECHNICAL_REVIEWER,
                        display_name=a.name))
            db.commit()
        print("technical_reviewer created")
    elif a.cmd == "verify-audit":
        with get_engine().connect() as c:
            bad = c.scalar(text("SELECT audit_log_verify()"))
        print(json.dumps({"chain_intact": bad is None, "first_bad_id": bad}))
        return 0 if bad is None else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
