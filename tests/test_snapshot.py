import io
import json
import unittest
from contextlib import redirect_stdout
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from cli import main
from inflation import enag_rates, month_number, rates_to_index
from providers import TUIK_SOURCE

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


class PublishedSnapshotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = json.loads((DATA_DIR / "inflation.json").read_text())

    def test_each_series_has_valid_monthly_observations(self):
        self.assertEqual(self.snapshot["schema_version"], 2)
        self.assertEqual(
            [(series["id"], series["currency"]) for series in self.snapshot["series"]],
            [
                ("us-cpi", "USD"),
                ("tuik-cpi", "TRY"),
                ("enag-cpi", "TRY"),
                ("euro-area-hicp", "EUR"),
                ("ito-istanbul-cpi", "TRY"),
                ("uk-cpi", "GBP"),
                ("japan-cpi", "JPY"),
                ("canada-cpi", "CAD"),
            ],
        )
        for series in self.snapshot["series"]:
            with self.subTest(series=series["id"]):
                self.assertTrue(series["source_url"].startswith("https://"))
                self.assertTrue(series["index_basis"])
                month_number(series["start_month"])
                values = series["values"]
                self.assertGreater(len(values), 1)
                for offset, source in series.get("observation_sources", {}).items():
                    self.assertEqual(offset, str(int(offset)))
                    self.assertIn(int(offset), range(len(values)))
                    self.assertTrue(source.startswith("https://"))
                levels = [Decimal(value) for value in values if value is not None]
                self.assertTrue(levels)
                self.assertTrue(
                    all(value.is_finite() and value > 0 for value in levels)
                )

    def test_enag_snapshot_matches_the_maintained_monthly_rates(self):
        rates = enag_rates((DATA_DIR / "enag-monthly.tsv").read_text())
        expected = rates_to_index(rates, "2019-12", Decimal(100))[1:]
        enag = next(
            series for series in self.snapshot["series"] if series["id"] == "enag-cpi"
        )
        first = month_number(enag["start_month"])
        sources = enag.get("observation_sources", {})
        for row in expected:
            offset = month_number(row.month) - first
            self.assertEqual(Decimal(enag["values"][offset]), row.value)
            self.assertEqual(sources.get(str(offset), ""), row.source_url)

    def test_both_extended_series_disclose_backfilled_months(self):
        by_id = {series["id"]: series for series in self.snapshot["series"]}
        for series_id in ("enag-cpi", "ito-istanbul-cpi"):
            series = by_id[series_id]
            self.assertEqual(series["start_month"], by_id["tuik-cpi"]["start_month"])
            self.assertEqual(series["observation_sources"]["0"], TUIK_SOURCE)

    def test_gap_check_reports_unpublished_us_cpi_without_failing(self):
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(["gaps", "--check"])
        self.assertEqual(code, 0)
        self.assertIn("us-cpi", output.getvalue())
        self.assertIn("2025-10", output.getvalue())
        self.assertIn("https://www.bls.gov/", output.getvalue())

    def test_gap_check_fails_on_an_unexplained_missing_month(self):
        snapshot = {
            "series": [
                {
                    "id": "example",
                    "start_month": "2025-12",
                    "values": ["100", None, "101"],
                }
            ]
        }
        with TemporaryDirectory() as directory:
            path = Path(directory) / "feed.json"
            path.write_text(json.dumps(snapshot), encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                code = main(["gaps", "--check", "--input", str(path)])
        self.assertEqual(code, 1)
        self.assertIn("example", output.getvalue())
        self.assertIn("2026-01", output.getvalue())
        self.assertIn("Unexplained", output.getvalue())
