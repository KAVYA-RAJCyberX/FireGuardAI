"""CLI utility for FireGuard AI SQLite database backup and restore."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.services.system_ops import create_database_backup, restore_database_backup


def main() -> None:
    parser = argparse.ArgumentParser(description="FireGuard AI Database Backup & Restore")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("backup", help="Create a consistent SQLite database backup")
    restore_p = sub.add_parser("restore", help="Restore a SQLite backup by filename")
    restore_p.add_argument("filename", help="Backup filename inside data/backups/")
    args = parser.parse_args()

    if args.cmd == "backup":
        print(create_database_backup())
    elif args.cmd == "restore":
        print(restore_database_backup(args.filename))


if __name__ == "__main__":
    main()
