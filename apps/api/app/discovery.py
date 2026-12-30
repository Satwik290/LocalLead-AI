"""Load OpenStreetMap places.  python -m app.discovery load FILE.osm.pbf --country IN"""

import argparse
from collections import Counter
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.discovery.osm import load


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.discovery")
    parser.add_argument("command", choices=["load"])
    parser.add_argument("file", type=Path)
    parser.add_argument("--country", required=True)
    args = parser.parse_args()
    if not args.file.is_file():
        parser.error(f"No such file: {args.file}")
    engine = create_engine(get_settings().migration_database_url)
    try:
        with Session(engine) as session, session.begin():
            counts = load(session, args.file, args.country.upper())
    except ValueError as e:
        raise SystemExit(str(e)) from None
    totals: Counter[str] = Counter()
    for (_, category), n in counts.items():
        totals[category] += n
    print(f"{len({city for city, _ in counts})} cities and towns")
    for category, n in sorted(totals.items()):
        print(f"{category:22} {n}")


if __name__ == "__main__":
    main()
