import csv
import logging
import re
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.downloader.invoice_downloader import InvoiceDownloader
from app.source.invoice_source import InvoiceSource

log = logging.getLogger(__name__)
COLUMNS = "id_scrapping nm_store id_cnpj id_store_state_code dt_purchase id_nfce id_item ds_item qt_item tp_unit vl_unit vl_total".split()


@contextmanager
def atomic_file(path):
    stream = NamedTemporaryFile("w", dir=path.parent, newline="", encoding="utf-8", delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            yield stream
        for delay in (0, 0.1, 0.3, 0.7, 1.5):
            time.sleep(delay)
            try:
                temp.replace(path)
                break
            except PermissionError:
                if delay == 1.5:
                    raise
    finally:
        temp.unlink(missing_ok=True)


def pending(path):
    return path.with_suffix(".pending.csv")


def save(path, headers, rows):
    alternate = pending(path)
    try:
        write_csv(path, headers, rows)
    except PermissionError:
        write_csv(alternate, headers, rows)
        log.warning("Cannot replace %s. Latest results saved to %s. Close the CSV and rerun to update the original.", path, alternate)
        return
    try:
        alternate.unlink(missing_ok=True)
    except PermissionError:
        log.warning("Could not remove older copy %s", alternate)


def write_csv(path, headers, rows):
    with atomic_file(path) as stream:
        writer = csv.writer(stream, delimiter=";", quoting=csv.QUOTE_ALL)
        writer.writerow(headers)
        writer.writerows(rows)


class InvoicePipeline:
    def __init__(self, config):
        self.config = config
        self.folder = Path(config.dir.output_html)
        self.folder.mkdir(parents=True, exist_ok=True)
        output = Path(config.dir.output)
        output.mkdir(parents=True, exist_ok=True)
        self.report = output / f"{config.year}_failed_nfces.csv"
        self.items = output / f"{config.year}_purchase_data_items.csv"
        self.ids = {}
        self.failures = {}
        for path in sorted(self.folder.glob("*.html")):
            match = re.fullmatch(r"([0-9]+)_([0-9]{44})", path.stem)
            if match:
                ident, key = match.groups()
                self.register(key, ident)
            else:
                log.warning("Ignoring unexpected filename %s", path.name)
        report = self.report
        alternate = pending(report)
        if alternate.exists() and (not report.exists() or alternate.stat().st_mtime_ns >= report.stat().st_mtime_ns):
            report = alternate
            log.warning("Using latest failure report from %s", report)
        if report.exists():
            with report.open(encoding="utf-8-sig", newline="") as stream:
                for row in csv.DictReader(stream, delimiter=";"):
                    key = row["nfce"]
                    self.register(key, row["nfce_id"])
                    self.failures[key, row.get("stage", "process")] = row.get("reason", "Previous failure")
        self.saved_failures = self.failures.copy()
        self.next_id = max(map(int, self.ids.values()), default=0) + 1

    def register(self, key, ident):
        if not re.fullmatch("[0-9]+", ident) or not re.fullmatch("[0-9]{44}", key):
            raise ValueError("Invalid NF ID or key in failure report")
        if self.ids.setdefault(key, ident) != ident:
            raise ValueError(f"Conflicting IDs for NF ending {key[-6:]}")

    def path(self, key):
        return self.folder / f"{self.ids[key]}_{key}.html"

    def record(self, key, stage, error=None):
        if error is None:
            self.failures.pop((key, stage), None)
        else:
            log.exception("NF %s failed during %s", self.ids[key], stage)
            self.failures[key, stage] = f"{type(error).__name__}: {error}".splitlines()[0]

    def flush_report(self):
        if (self.failures == self.saved_failures and self.report.exists()
                and not pending(self.report).exists()):
            return
        save(self.report, ["nfce_id", "nfce", "stage", "reason"],
             [[self.ids[k], k, step, reason] for (k, step), reason in self.failures.items()])

        self.saved_failures = self.failures.copy()

    def select(self, requested, failed, refresh):
        if failed:
            return [key for key, stage in self.failures if stage == "download"]
        keys = {}
        for value in requested or InvoiceSource(self.config).run():
            key = "".join(value.split())
            if requested and re.fullmatch("[0-9]{1,43}", key):
                matches = [k for k, ident in self.ids.items() if int(ident) == int(key)]
                if len(matches) != 1:
                    raise ValueError(f"Unknown or ambiguous ID {key}. Supply the 44-digit key.")
                key = matches[0]
            if not re.fullmatch("[0-9]{44}", key):
                raise ValueError("Expected a 44-digit NFC-e key")
            if key not in self.ids:
                self.ids[key] = f"{self.next_id:03}"
                self.next_id += 1
            if requested or refresh or not self.path(key).exists():
                keys[key] = None
        return list(keys)

    def download(self, requested=None, failed=False, refresh=False):
        keys = self.select(requested, failed, refresh)
        errors = 0
        with ExitStack() as stack:
            if keys:
                downloader = stack.enter_context(InvoiceDownloader(self.config))
            for index, key in enumerate(keys, 1):
                log.info("Downloading NF %s (%s/%s)", self.ids[key], index, len(keys))
                try:
                    html = downloader.run(key)
                    with atomic_file(self.path(key)) as stream:
                        stream.write(html)
                except Exception as exc:
                    errors += 1
                    self.record(key, "download", exc)
                else:
                    self.record(key, "download")
                if self.failures != self.saved_failures and not pending(self.report).exists():
                    self.flush_report()
        self.flush_report()
        log.info("Downloaded %s, failed %s", len(keys) - errors, errors)
        return int(bool(errors))

    def process(self):
        from app.parser.invoice_parser import InvoiceParser

        rows = []
        errors = 0
        files = [key for key in self.ids if self.path(key).is_file()]
        if not files:
            raise ValueError("No saved receipts found. Run download first.")
        for key in files:
            log.info("Processing NF %s", self.ids[key])
            try:
                items = InvoiceParser(self.path(key).name, self.config).run()
                if not items or any(len(row) != len(COLUMNS) for row in items):
                    raise ValueError("Missing or malformed receipt items")
                rows.extend(items)
            except Exception as exc:
                errors += 1
                self.record(key, "process", exc)
            else:
                self.record(key, "process")
        self.flush_report()
        if rows:
            save(self.items, COLUMNS, rows)
        log.info("Exported %s items from %s receipts, failed %s", len(rows), len(files)-errors, errors)
        return int(bool(errors))
