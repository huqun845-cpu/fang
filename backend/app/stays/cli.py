"""Collect short stays from the command line, e.g. from cron or Windows Task Scheduler.

    python -m app.stays.cli --check-in 2026-12-08 --check-out 2026-12-11 --check-out 2026-12-12 \
        --bedrooms 2 3 4 --out ./out

Writes stays.json, stays.xlsx and stays.html (photo gallery) into --out.
"""
import argparse
import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from app.core.secrets import firecrawl_key
from app.stays.alexandria import alexandria_caller
from app.stays.export import to_html, to_xlsx
from app.stays.jobs import JobProgress, collect
from app.stays.merge import filter_stays
from app.stays.models import StayQuery


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Collect whole-home short stays from Booking, Airbnb and Agoda")
    ap.add_argument("--check-in", type=date.fromisoformat,
                    help="YYYY-MM-DD; or use --days-ahead")
    ap.add_argument("--days-ahead", type=int, help="check in this many days from today")
    ap.add_argument("--check-out", type=date.fromisoformat, action="append", default=[])
    ap.add_argument("--nights", type=int, action="append", default=[],
                    help="alternative to --check-out, may repeat")
    ap.add_argument("--bedrooms", type=int, nargs="+", default=[2, 3, 4])
    ap.add_argument("--platforms", nargs="+", default=["booking", "airbnb", "agoda"])
    ap.add_argument("--max-calls", type=int, default=400)
    ap.add_argument("--agoda-max-pages", type=int, default=20)
    ap.add_argument("--max-station-m", type=int, default=None,
                    help="only keep stays this close to a station in the exports")
    ap.add_argument("--out", type=Path, default=Path("out"))
    a = ap.parse_args(argv)

    check_in = a.check_in or (datetime.now(UTC) + timedelta(hours=8)).date() + timedelta(days=a.days_ahead or 0)
    outs = a.check_out + [check_in + timedelta(days=n) for n in a.nights]
    q = StayQuery(check_in=check_in, check_outs=outs, bedrooms=a.bedrooms, platforms=a.platforms,
                  max_calls=a.max_calls, agoda_max_pages=a.agoda_max_pages)
    progress = JobProgress()
    stays = asyncio.run(collect(q, alexandria_caller(firecrawl_key()), progress))
    for line in progress.log:
        print(line)
    if a.max_station_m is not None:
        stays = filter_stays(stays, max_station_m=a.max_station_m)
    a.out.mkdir(parents=True, exist_ok=True)
    co = [c.isoformat() for c in q.check_outs]
    (a.out / "stays.json").write_text(json.dumps([s.model_dump(mode="json") for s in stays],
                                                 ensure_ascii=False), encoding="utf-8")
    (a.out / "stays.xlsx").write_bytes(to_xlsx(stays, co, check_in.isoformat()))
    (a.out / "stays.html").write_text(to_html(stays, co, check_in.isoformat()), encoding="utf-8")
    print(f"{len(stays)} stays written to {a.out}/ ({progress.calls} provider calls)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
