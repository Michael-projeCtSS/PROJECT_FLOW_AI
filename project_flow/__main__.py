import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from .core import manual, process
from .store import DEFAULT_DB, DEFAULT_MAILBOX, StoreError, connect, handle_message, ingest_project


def utc_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError('--now must include a UTC offset, e.g. 2026-11-28T12:00:00Z')
    return parsed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Offline draft-only demonstration')
    parser.add_argument('--root', type=Path, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--mail', type=Path, help='process one mail JSON (P00 behaviour without --db)')
    source.add_argument('--ingest', metavar='PROJECT_ID', help='record a snapshot of one registered project (needs --db)')
    parser.add_argument('--as-of', type=date.fromisoformat, required=True)
    parser.add_argument('--db', type=Path, nargs='?', const=DEFAULT_DB, default=None,
                        help=f'persist to SQLite (default path when given without value: {DEFAULT_DB})')
    parser.add_argument('--mailbox', default=DEFAULT_MAILBOX)
    parser.add_argument('--now', type=utc_datetime, default=None, help='UTC clock override (ISO 8601)')
    args = parser.parse_args(argv)
    if args.ingest and args.db is None:
        parser.error('--ingest requires --db')
    mail = None
    if args.mail:
        try:
            mail = json.loads(args.mail.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            mail = None
    if args.db is None:
        result = process(args.root, mail, args.as_of)
    else:
        now = args.now or datetime.now(timezone.utc)
        try:
            conn = connect(args.db)
            try:
                result = (ingest_project(conn, args.root, args.ingest, args.as_of, now) if args.ingest
                          else handle_message(conn, args.root, mail, args.as_of, now, args.mailbox))
            finally:
                conn.close()
        except StoreError as exc:
            result = manual(exc.code)
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
