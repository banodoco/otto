"""Offline cost accounting tests using synthetic provider responses only."""

import importlib.util
import os
import tempfile
import unittest
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

SCRIPT = Path(__file__).with_name("spend.py")
spec = importlib.util.spec_from_file_location("cost_accounting_spend", SCRIPT)
spend = importlib.util.module_from_spec(spec)
spec.loader.exec_module(spend)
D = Decimal
DAY = date(2026, 1, 2)
END = DAY + timedelta(days=1)


def aws_result(groups, end=END):
    return {
        "ResultsByTime": [
            {
                "TimePeriod": {"Start": str(DAY), "End": str(end)},
                "Estimated": False,
                "Groups": [
                    {
                        "Keys": [service, usage],
                        "Metrics": {"UnblendedCost": {"Amount": amount, "Unit": currency}},
                    }
                    for service, usage, amount, currency in groups
                ],
            }
        ]
    }


class AccountingTests(unittest.TestCase):
    def setUp(self):
        self.rows = defaultdict(D)
        env = patch.dict(os.environ, {"SPEND_AWS_PROFILE": "test", "SPEND_MODAL_PROFILE": "test"})
        env.start()
        self.addCleanup(env.stop)

    def totals(self):
        result = defaultdict(D)
        for (kind, _), amount in self.rows.items():
            result[kind] += amount
        return dict(result)

    def test_aws_categories_and_precision(self):
        data = aws_result(
            [
                ("Amazon Bedrock", "USE1-model-input-tokens", ".0004", "USD"),
                ("Amazon Bedrock", "USE1-model-cached-token-read", ".0002", "USD"),
                ("Amazon Bedrock", "USE1-provisioned-model-hours", "1", "USD"),
                ("Amazon EC2", "BoxUsage:m7i.large", "2", "USD"),
                ("Amazon EC2", "BoxUsage:g6.xlarge", "3", "USD"),
                ("Amazon S3", "Requests", "4", "USD"),
            ]
        )
        with patch.object(spend, "cli", return_value=data) as cli:
            spend.aws(DAY, END, self.rows)
        cli.assert_called_once()
        self.assertEqual(
            self.totals(),
            {
                "LLM": D(".0006"),
                "Other": D(5),
                "VM": D(2),
                "GPU": D(3),
            },
        )
        self.assertEqual(sum(self.rows.values()), D("10.0006"))

    def test_aws_rejects_currency_and_interval(self):
        cases = [
            aws_result([("Amazon S3", "Requests", "1", "EUR")]),
            aws_result([], end=END + timedelta(days=1)),
        ]
        for data in cases:
            with self.subTest(data=data), patch.object(spend, "cli", return_value=data):
                with self.assertRaises(ValueError):
                    spend.aws(DAY, END, defaultdict(D))

    def test_modal_token_gpu_cpu(self):
        data = [
            dict(
                interval_start=str(DAY),
                interval_end=str(END),
                resource=resource,
                description="ep-test-model",
                object_id="synthetic",
                cost=cost,
            )
            for resource, cost in [
                ("input tokens", ".004"),
                ("NVIDIA A100 GPU", "2"),
                ("CPU", ".5"),
            ]
        ]
        with patch.object(spend, "cli", return_value=data):
            spend.modal(DAY, END, self.rows)
        self.assertEqual(self.totals(), {"LLM": D(".004"), "GPU": D(2), "Other": D(".5")})
        self.assertEqual(sum(self.rows.values()), D("2.504"))

    def test_modal_rejects_wrong_interval(self):
        data = [
            dict(
                interval_start=str(END),
                interval_end=str(END + timedelta(days=1)),
                resource="CPU",
                description="",
                object_id="synthetic",
                cost="1",
            )
        ]
        with patch.object(spend, "cli", return_value=data):
            with self.assertRaises(ValueError):
                spend.modal(DAY, END, self.rows)

    def test_google_csv_filters_day_and_groups_once(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "billing.csv"
            path.write_text(
                "Date,Service description,SKU description,Usage cost (€)\n"
                "2026-01-02,Vertex AI,Model Input Tokens,0.12\n"
                "2026-01-02,Vertex AI,Model Output Tokens,0.23\n"
                "2026-01-02,Compute Engine,NVIDIA GPU,2.50\n"
                "2026-01-02,Compute Engine,CPU,1.00\n"
                "2026-01-03,Vertex AI,Model Input Tokens,99\n",
                encoding="utf-8",
            )
            with patch.object(spend, "bigquery", side_effect=AssertionError("network")):
                spend.google(DAY, self.rows, path, "America/Los_Angeles")
        self.assertEqual(self.totals(), {"LLM": D(".35"), "GPU": D("2.50"), "Other": D(1)})
        self.assertEqual(sum(self.rows.values()), D("3.85"))

    def test_google_bigquery_groups_and_rejects_currency(self):
        data = [
            ("Vertex AI", "Model Input Tokens", "EUR", ".1"),
            ("Vertex AI", "Model Output Tokens", "EUR", ".2"),
            ("Compute Engine", "NVIDIA GPU", "EUR", "3"),
        ]
        with patch.object(spend, "bigquery", return_value=iter(data)) as query:
            spend.google(DAY, self.rows, None, "UTC")
        query.assert_called_once_with(DAY, "UTC")
        self.assertEqual(self.totals(), {"LLM": D(".3"), "GPU": D(3)})
        with patch.object(spend, "bigquery", return_value=[("Vertex AI", "Tokens", "USD", "1")]):
            with self.assertRaises(ValueError):
                spend.google(DAY, defaultdict(D), None, "UTC")

    def test_report_keeps_charge_detail_and_no_false_zero(self):
        aws = aws_result([("Example (Amazon Bedrock Edition)", "cache_read_tokens", ".031", "USD")])
        modal = [
            dict(
                interval_start=str(DAY),
                resource="L40S",
                cost=".07",
                object_id="app",
                description="render",
                environment="main",
            )
        ]
        args = SimpleNamespace(day=DAY, google_csv=None, google_zone="UTC")
        with (
            patch.object(spend, "cli", side_effect=[aws, modal]),
            patch.object(spend, "bigquery", return_value=[]),
        ):
            results = spend.report(args)["providers"]
        self.assertEqual(results["AWS"]["lines"][0]["usage_type"], "cache_read_tokens")
        self.assertEqual(results["AWS"]["groups"]["LLM"]["items"], {"Example": D(".031")})
        self.assertEqual(results["Modal"]["lines"][0]["object_id"], "app")
        self.assertEqual(results["Modal"]["total"], "0.07")
        self.assertIn("error", results["Google"])
        self.assertNotIn("total", results["Google"])

    def test_invalid_export_name_refused_before_query(self):
        with patch.dict(
            os.environ,
            {
                "SPEND_GOOGLE_PROJECT": "test-project",
                "SPEND_GOOGLE_LOCATION": "EU",
                "SPEND_GOOGLE_TABLE": "test-project.dataset.table` WHERE true",
            },
        ):
            with self.assertRaises(ValueError):
                list(spend.bigquery(DAY, "UTC"))

    def test_money_rounds_only_at_display(self):
        self.assertEqual(spend.money(D(".004") + D(".004")), "0.01")
        self.assertEqual(spend.money(D("1.005")), "1.01")


if __name__ == "__main__":
    unittest.main()
