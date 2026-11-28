import argparse
import json
from datetime import date
from pathlib import Path
from .core import process


def main():
    parser = argparse.ArgumentParser(description='Offline draft-only demonstration')
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--mail', type=Path, required=True)
    parser.add_argument('--as-of', type=date.fromisoformat, required=True)
    args = parser.parse_args()
    try:
        mail = json.loads(args.mail.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        mail = None
    print(json.dumps(process(args.root, mail, args.as_of), ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
