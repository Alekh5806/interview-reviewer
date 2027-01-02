"""Offline reconciliation. Flat answer arrays cannot establish interview boundaries."""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

import click
from openpyxl import load_workbook

from .config import BACKEND_DIR
from .database import db
from .roster import normalize_excel_dob


def roster_rows(path):
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = []
        for key, dob in book.active.iter_rows(min_row=2, max_col=2, values_only=True):
            if key is None and dob is None:
                continue
            # Numeric cells may already have lost leading zeros. Require explicit review.
            identifier = key.strip() if isinstance(key, str) else ""
            rows.append((identifier, normalize_excel_dob(dob)))
    finally:
        book.close()
    counts = Counter(key for key, _ in rows)
    valid = [key for key, dob in rows if key and len(key) <= 64 and dob and counts[key] == 1]
    return len(rows), valid


def audit_history(paths):
    answers = invalid = 0
    for path in paths:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            groups = raw.values() if isinstance(raw, dict) else [raw]
            for items in groups:
                if isinstance(items, list):
                    answers += len(items)
                else:
                    invalid += 1
        except (OSError, ValueError):
            invalid += 1
    return answers, invalid


def install_legacy(app):
    cfg = app.config

    @app.cli.command("audit-legacy")
    @click.option("--roster", type=click.Path(exists=True, path_type=Path))
    def audit(roster):
        """Print counts only. Legacy files remain isolated from application reads and writes."""
        if roster or (cfg["AUTH_MODE"] == "local" and cfg["ROSTER"].is_file()):
            count, valid = roster_rows(roster or cfg["ROSTER"])
            click.echo(f"Roster rows: {count}, eligible: {len(valid)}, quarantined: {count - len(valid)}")
        paths = list(cfg["STATE_DIR"].glob("*.json"))
        history = BACKEND_DIR / "interview_history.json"
        if history.exists():
            paths.append(history)
        answers, invalid = audit_history(paths)
        click.echo(f"Legacy files: {len(paths)}, quarantined answers: {answers}, invalid groups: {invalid}")
        click.echo("No records written. Keep unverified originals outside the live database.")

    @app.cli.command("import-roster")
    @click.argument("source", type=click.Path(exists=True, path_type=Path))
    @click.option("--apply", is_flag=True)
    def import_roster(source, apply):
        """Seed local account mappings only. Dates never enter the application database."""
        if cfg["AUTH_MODE"] != "local":
            raise click.ClickException("Hosted identities require verified invitations.")
        count, valid = roster_rows(source)
        existing = 0
        with db().transaction(write=apply) as conn:
            for enrollment in valid:
                key = "local:" + enrollment
                if conn.execute("SELECT 1 FROM accounts WHERE identity = ?", (key,)).fetchone():
                    existing += 1
                elif apply:
                    conn.execute("INSERT INTO accounts VALUES (?, ?, ?, 1)", (uuid4().hex, key, key))
        click.echo(f"Rows: {count}, existing: {existing}, {'inserted' if apply else 'eligible new'}: "
                   f"{len(valid)-existing}, quarantined: {count-len(valid)}")

    @app.cli.command("import-identities")
    @click.argument("source", type=click.Path(exists=True, path_type=Path))
    @click.option("--apply", is_flag=True)
    def import_identities(source, apply):
        """Copy Phase 1 SQLite accounts to PostgreSQL without sessions or credentials."""
        if not cfg["DATABASE_URL"]:
            raise click.ClickException("Configure a dedicated PostgreSQL destination first.")
        prefix = "local:" if cfg["AUTH_MODE"] == "local" else "email:"
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as old:
            rows = old.execute("SELECT id, identity, subject, active FROM accounts").fetchall()
        existing = 0
        with db().transaction(write=apply) as conn:
            for row in rows:
                uid, identity, subject, active = row
                if not identity.startswith(prefix) or active not in (0, 1):
                    raise click.ClickException("Identity mode mismatch. No changes applied.")
                matches = conn.execute("""SELECT id, identity, subject, active FROM accounts
                                          WHERE id = ? OR identity = ? OR subject = ?""",
                                       (uid, identity, subject)).fetchall()
                if matches == [row]:
                    existing += 1
                elif matches:
                    raise click.ClickException("Conflicting identity. Reconcile manually before retrying.")
                elif apply:
                    conn.execute("INSERT INTO accounts VALUES (?, ?, ?, ?)", row)
        click.echo(f"Source: {len(rows)}, existing: {existing}, "
                   f"{'inserted' if apply else 'eligible new'}: {len(rows)-existing}")
