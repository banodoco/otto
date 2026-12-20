# Daily provider costs

[spend.py](spend.py) is the private collector prototype for the [accounting pack](../accountant.md). It reads gross usage by model and machine. It cannot identify the paying task from a daily bill alone. Do not send its output to a public issue or commit it to the repository.

## Use on an authorized reporting host

Run from this directory with Python 3.11+, uv, AWS CLI v2 and the Modal CLI on PATH. Use existing billing profiles with read access. Set the following variables outside Git.

| Setting | Meaning |
| --- | --- |
| `SPEND_AWS_PROFILE` | AWS profile with Cost Explorer access |
| `SPEND_MODAL_PROFILE` | Modal CLI profile for one workspace with billing reports |
| `SPEND_GOOGLE_PROJECT` | Google project that runs the query |
| `SPEND_GOOGLE_TABLE` | Full standard export name, such as `example-project.billing.gcp_billing_export_v1_ABC_DEF_GHI` |
| `SPEND_GOOGLE_LOCATION` | BigQuery dataset location, such as `EU` |

BigQuery uses Google Application Default Credentials and a 1 GB query cap. Billing and query APIs can incur charges. The CSV option skips Google login and the three Google settings. It still queries AWS and Modal.

```sh
./spend.py
./spend.py 2026-12-19 --google-zone UTC --json
./spend.py 2026-12-19 --google-csv /private/path/to/date-by-sku.csv
```

The date defaults to yesterday in the chosen Google time zone. The dashboard comparison uses UTC for AWS and Modal and Pacific time for Google. For cross-provider reconciliation select UTC for all three. The English Google Date › SKU CSV uses Pacific dates and rounded euro amounts. It cannot supply UTC totals.

JSON includes a collection timestamp, day, basis and provider sections with currency, zone, source, detailed lines and grouped totals. Lines retain AWS service and usage type, Modal app and resource, or Google service and SKU description. They and the grouped totals describe the **same** usage. Sum once. Keep the account alias with each snapshot on the reporting host. Repeated snapshots for the same scope replace prior estimates. Label partial periods and late adjustments.

The collector covers AWS Usage records at unblended cost in USD, Modal resource reports in USD and Google regular usage in EUR. No FX conversion, credits, tax reconciliation, RunPod collection or invoice finality is implied. Classification follows provider naming conventions. Inspect Other and unfamiliar names. An unavailable source or empty day produces an error and nonzero exit while preserving other results. Missing data must never close a finding.

## Verification

Run `python3 -m unittest discover -s . -p test_spend.py` here for offline synthetic tests. The December 19 comparison reproduced the dashboard totals to the cent for AWS and Modal. Google CSV agreed within one cent after SKU rounding. The Google account accepted a query, but its standard export table was unavailable at validation time. Live BigQuery billing parity remains open. Private evidence stays outside this repository.
