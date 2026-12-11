import unittest
from decimal import Decimal

from inflation import (
    Observation,
    enag_rates,
    index_to_rates,
    rates_to_index,
    series_payload,
    table,
)
from providers import parse_fred, parse_tuik


class ConversionsTest(unittest.TestCase):
    def test_chain_from_an_explicit_anchor_and_recover_the_rates(self):
        rows = enag_rates("2020-01\t2.00\n2020-02\t3.00\thttps://enagrup.org/\n")
        index = rates_to_index(rows, "2019-12", Decimal(200))
        self.assertEqual([row.value for row in index], [200, 204, Decimal("210.12")])
        self.assertEqual(index[2].source_url, "https://enagrup.org/")
        self.assertEqual(index_to_rates(index)[1:], rows)

    def test_deflation(self):
        index = rates_to_index(
            [Observation("2024-01", Decimal("-2.5"))], "2023-12", Decimal(100)
        )
        self.assertEqual(index[-1].value, Decimal("97.5"))

    def test_anchor_must_precede_the_first_rate(self):
        with self.assertRaisesRegex(ValueError, "immediately precede"):
            rates_to_index(enag_rates("2020-02\t3"), "2019-12", Decimal(100))

    def test_reject_missing_and_invalid_rates(self):
        with self.assertRaisesRegex(ValueError, "missing rate for 2020-02"):
            rates_to_index(
                enag_rates("2020-01\t2\n2020-03\t3"), "2019-12", Decimal(100)
            )
        with self.assertRaisesRegex(ValueError, "exceed -100"):
            rates_to_index(enag_rates("2020-01\t-100"), "2019-12", Decimal(100))

    def test_skip_monthly_changes_on_both_sides_of_an_index_gap(self):
        rows = table(
            "month,index\n2025-09,100\n2025-11,110\n2025-12,121\n", ",", "index"
        )
        self.assertEqual(
            [row.value for row in index_to_rates(rows)], [None, None, None, 10]
        )

    def test_index_payload_rejects_duplicates_and_nonpositive_levels(self):
        row = Observation("2005-01", Decimal(1))
        with self.assertRaisesRegex(ValueError, "Duplicate month"):
            series_payload("id", "TRY", "", "", [row, row])
        with self.assertRaisesRegex(ValueError, "must be positive"):
            series_payload("id", "TRY", "", "", [Observation("2005-01", Decimal(0))])


class UpstreamTest(unittest.TestCase):
    def test_fred_preserves_explicit_missing_observation(self):
        source = "observation_date,CPIAUCNS\n2025-09-01,324.800\n2025-10-01,\n"
        self.assertEqual(parse_fred(source)[-1], Observation("2025-10", None))

    def test_tuik_selects_monthly_all_items_index_in_current_base(self):
        source = (
            "REF_AREA,FREQ,INDICATOR,DEGISIM,BASE_PER,COICOP_2018,TIME_PERIOD,OBS_VALUE\n"
            "TR,M,F_TFE,1,2025,0,2026-11,142.33\n"
            "TR,M,F_TFE,2,2025,0,2026-11,1.11\n"
            "TR,M,F_TFE,1,2003,0,2026-11,3500\n"
        )
        self.assertEqual(
            parse_tuik(source), [Observation("2026-11", Decimal("142.33"))]
        )
