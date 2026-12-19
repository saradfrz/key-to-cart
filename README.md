# KeyToCart

**From invoice keys to item-level purchase data.**

KeyToCart is a Python data ingestion and processing project built to reconstruct my purchase history from electronic consumer invoices (NFC-e) linked to my CPF. It reads invoice access keys from a manually downloaded **Nota Fiscal Gaúcha (NFG)** history file, retrieves receipt HTML from **SEFAZ-RS**, and extracts purchase and product details for CSV export.

The project applies data engineering practices to personal spending data: configuration-driven execution, separate source and parsing components, raw HTML capture, download retries, and tabular outputs for downstream analysis.

## Purpose
Purchase history becomes more useful when individual receipts can be analyzed together. KeyToCart aims to consolidate merchant, product, quantity, and price information into a dataset that can support spending analysis, purchase frequency reporting, and price comparisons over time.

Its coverage depends on the keys available in the supplied NFG export and the receipts successfully retrieved and parsed. It does not discover receipts by querying a CPF directly.

## Setup and commands

Run from the project root in PowerShell with Python 3.12 and Google Chrome installed.

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py download
python main.py download --nf 001
python main.py download --failed
python main.py download --all
python main.py process
```

Place the NFG export in input/ with the configured year in the filename and keys in column seven.
Download skips existing files. Use --all to refresh every input key or --nf to refresh one
existing ID or a 44-digit key, including a new key. Repeat --nf for several receipts.
IDs come from saved filenames and the failure report. New IDs follow the largest existing ID.
Run one command at a time. Use a separate output_html directory for each year.
Chrome runs under a temporary profile connected through a local Playwright CDP WebSocket.
Set invoice_downloader.chrome_path in config.json if Chrome is installed elsewhere.

Process reads all saved ID_KEY.html receipts offline and writes output/YEAR_purchase_data_items.csv.
A failed refresh preserves the previous file, so processing still includes that saved version.
Both stages maintain output/YEAR_failed_nfces.csv with nfce_id, nfce, stage and reason.
Use --failed for download failures. Rerun process after correcting parsing failures.
Both reports use semicolons. Import keys as text to preserve all 44 digits.
Logs append to info.log and error.log in dir.logs and rotate at 5 MB with three backups.
A nonzero exit indicates a failure in the current run.

### Intended item-level schema

Each row represents one receipt line item, with invoice and merchant attributes repeated across items. These are the column names currently declared by the pipeline:

| Column | Meaning |
| --- | --- |
| `id_scrapping` | Run-local sequence identifier; original spelling retained. |
| `nm_store` | Merchant name. |
| `id_cnpj` | Merchant CNPJ, not the consumer's CPF. |
| `id_store_state_code` | Merchant state registration. |
| `dt_purchase` | Invoice issue date and time. |
| `id_nfce` | Invoice access key. |
| `id_item` | Product code reported on the receipt. |
| `ds_item` | Product description. |
| `qt_item` | Purchased quantity. |
| `tp_unit` | Unit of measure. |
| `vl_unit` | Unit price. |
| `vl_total` | Line-item total. |

