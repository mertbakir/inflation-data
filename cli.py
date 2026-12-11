"""Convert monthly CPI levels and rates, or fetch the latest feed."""

import argparse
import csv
import json
import sys
from pathlib import Path

from inflation import (
    bls_indices,
    decimal_value,
    enag_rates,
    index_to_rates,
    rates_to_index,
    table,
    tuik_rates,
    write_table,
)
from providers import refresh_feed

DATA_DIR = Path(__file__).resolve().parent / "data"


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
    main()
