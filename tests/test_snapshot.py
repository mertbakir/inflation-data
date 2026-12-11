import json
import unittest
from decimal import Decimal
from pathlib import Path

from inflation import enag_rates, month_number, rates_to_index

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


class PublishedSnapshotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = json.loads((DATA_DIR / "inflation.json").read_text())

    def test_each_series_has_valid_monthly_observations(self):
        self.assertEqual(self.snapshot["schema_version"], 1)
        self.assertEqual(
            [(series["id"], series["currency"]) for series in self.snapshot["series"]],
            [
                ("us-cpi", "USD"),
                ("tuik-cpi", "TRY"),
                ("enag-cpi", "TRY"),
                ("euro-area-hicp", "EUR"),
                ("ito-istanbul-cpi", "TRY"),
            ],
        )
        for series in self.snapshot["series"]:
            with self.subTest(series=series["id"]):
                self.assertTrue(series["source_url"].startswith("https://"))
                self.assertTrue(series["index_basis"])
                rows = series["observations"]
                self.assertGreater(len(rows), 1)
                months = [month_number(row["month"]) for row in rows]
                self.assertEqual(months, list(range(months[0], months[-1] + 1)))
                levels = [
                    Decimal(row["index"]) for row in rows if row["index"] is not None
                ]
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
        self.assertEqual(
            [
                (row["month"], Decimal(row["index"]), row.get("source_url", ""))
                for row in enag["observations"]
            ],
            [(row.month, row.value, row.source_url) for row in expected],
        )
