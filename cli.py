"""Convert monthly CPI levels and rates, or fetch the latest feed."""

import argparse
import csv
import json
import sys
from decimal import Decimal
from pathlib import Path

from inflation import (
    bls_indices,
    decimal_value,
    enag_rates,
    index_to_rates,
    month_name,
    month_number,
    rates_to_index,
    table,
    tuik_rates,
    write_table,
)
from providers import refresh_feed

DATA_DIR = Path(__file__).resolve().parent / "data"
KNOWN_GAPS = {
    ("us-cpi", "2025-10"): (
        "BLS did not publish all-items CPI for this month",
        "https://www.bls.gov/bls/2025-lapse-revised-release-dates.htm",
    ),
}


def write_state(payload, stream):
    print(
        "# Published inflation series\n\n"
        "Generated from [data/inflation.json](data/inflation.json). "
        "Index levels use each series’ own scale and are rounded to two decimals here.\n\n"
        "| Series | Currency | From | Latest observation | Latest index | Scale |\n"
        "| --- | --- | --- | --- | ---: | --- |",
        file=stream,
    )
    for series in payload["series"]:
        start = series["start_month"]
        values = series["values"]
        offset = next(
            (i for i in reversed(range(len(values))) if values[i] is not None), None
        )
        last = month_name(month_number(start) + offset) if offset is not None else "—"
        level = f"{Decimal(values[offset]):.2f}" if offset is not None else "—"
        print(
            f"| [`{series['id']}`]({series['source_url']}) | {series['currency']} "
            f"| {start} | {last} | {level} | {series['index_basis']} |",
            file=stream,
        )

    print("\n## Missing observations\n", file=stream)
    write_gaps(payload, stream)


def write_gaps(payload, stream):
    gaps = []
    for series in payload["series"]:
        start = month_number(series["start_month"])
        gaps.extend(
            (series["id"], month_name(start + offset))
            for offset, value in enumerate(series["values"])
            if value is None
        )
    if not gaps:
        print("No missing observations in the feed.", file=stream)
        return False

    print("| Series | Month | Reason |\n| --- | --- | --- |", file=stream)
    for series_id, month in gaps:
        known = KNOWN_GAPS.get((series_id, month))
        reason = f"[{known[0]}]({known[1]})" if known else "Unexplained"
        print(f"| `{series_id}` | {month} | {reason} |", file=stream)
    return any(gap not in KNOWN_GAPS for gap in gaps)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    to_index = commands.add_parser(
        "rates-to-index", help="Chain monthly percentage changes"
    )
    to_index.add_argument("input", type=Path)
    to_index.add_argument(
        "--format", choices=("csv", "tsv", "enag", "tuik"), default="csv"
    )
    to_index.add_argument("--anchor-month", required=True)
    to_index.add_argument("--anchor-value", default="100")
    to_rates = commands.add_parser(
        "index-to-rates", help="Compute month-over-month changes"
    )
    to_rates.add_argument("input", type=Path)
    to_rates.add_argument("--format", choices=("csv", "tsv", "bls"), default="csv")
    refresh = commands.add_parser(
        "refresh", help="Refresh the maintained monthly index feed"
    )
    refresh.add_argument("--enag", type=Path, default=DATA_DIR / "enag-monthly.tsv")
    refresh.add_argument("--output", type=Path, default=DATA_DIR / "inflation.json")
    state = commands.add_parser("state", help="Describe coverage in a feed as Markdown")
    state.add_argument("--input", type=Path, default=DATA_DIR / "inflation.json")
    gaps = commands.add_parser("gaps", help="List missing observations in a feed")
    gaps.add_argument("--input", type=Path, default=DATA_DIR / "inflation.json")
    gaps.add_argument("--check", action="store_true", help="Fail on unexplained gaps")
    args = parser.parse_args(argv)
    try:
        if args.command == "refresh":
            payload = refresh_feed(args.enag)
            temporary = args.output.with_suffix(args.output.suffix + ".tmp")
            temporary.write_text(
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
                encoding="utf-8",
            )
            temporary.replace(args.output)
        elif args.command == "state":
            write_state(json.loads(args.input.read_text(encoding="utf-8")), sys.stdout)
        elif args.command == "gaps":
            unexpected = write_gaps(
                json.loads(args.input.read_text(encoding="utf-8")), sys.stdout
            )
            return int(args.check and unexpected)
        else:
            text = args.input.read_text(encoding="utf-8-sig")
            delimiter = "\t" if args.format == "tsv" else ","
            if args.command == "rates-to-index":
                if args.format == "enag":
                    rows = enag_rates(text)
                elif args.format == "tuik":
                    rows = tuik_rates(text)
                else:
                    rows = table(text, delimiter, "monthly_percent")
                indices = rates_to_index(
                    rows, args.anchor_month, decimal_value(args.anchor_value)
                )
                write_table(indices, "index", sys.stdout)
            else:
                rows = (
                    bls_indices(text)
                    if args.format == "bls"
                    else table(text, delimiter, "index")
                )
                write_table(index_to_rates(rows), "monthly_percent", sys.stdout)
    except (OSError, ValueError, csv.Error, KeyError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    sys.exit(main())
