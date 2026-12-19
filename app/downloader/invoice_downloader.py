import logging
from app.parser.invoice_parser import validate_key
import os
import shutil
import subprocess
import time
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

log = logging.getLogger(__name__)


class InvoiceDownloader:
    def __init__(self, config):
        self.options = config.invoice_downloader
        self.stack = ExitStack()

    def __enter__(self):
        from playwright.sync_api import sync_playwright

        chrome = getattr(self.options, "chrome_path", None) or shutil.which("chrome")
        if not chrome:
            chrome = next((p for root in ("PROGRAMFILES", "LOCALAPPDATA", "PROGRAMFILES(X86)")
                           if root in os.environ
                           if (p := Path(os.environ[root]) / "Google/Chrome/Application/chrome.exe").is_file()), None)
        if not chrome:
            raise RuntimeError("Set invoice_downloader.chrome_path to the Chrome executable")
        try:
            pw = self.stack.enter_context(sync_playwright())
            profile = self.stack.enter_context(TemporaryDirectory(ignore_cleanup_errors=True))
            args = [chrome, "--remote-debugging-port=0", f"--user-data-dir={profile}",
                    "--no-first-run", "--no-default-browser-check"]
            if getattr(self.options, "headless", False):
                args.append("--headless=new")
            proc = subprocess.Popen(args + ["about:blank"], stderr=subprocess.DEVNULL)
            self.stack.callback(self.stop, proc)
            port_file = Path(profile) / "DevToolsActivePort"
            deadline = time.monotonic() + 20
            while not port_file.exists() or len(port_file.read_text().splitlines()) < 2:
                if proc.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("Chrome debugging port unavailable")
                time.sleep(0.1)
            port, path = port_file.read_text().splitlines()[:2]
            browser = pw.chromium.connect_over_cdp(f"ws://127.0.0.1:{port}{path}")
            self.stack.callback(browser.close)
            self.context = browser.contexts[0]
            self.stack.callback(browser.new_browser_cdp_session().send, "Browser.close")
            return self
        except BaseException:
            self.stack.close()
            raise

    @staticmethod
    def stop(proc):
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=5)

    def __exit__(self, *args):
        self.stack.close()

    def fetch(self, key):
        page = self.context.new_page()
        alerts = []

        def dismiss(dialog):
            alerts.append(dialog.message)
            dialog.dismiss()

        page.on("dialog", dismiss)
        try:
            deadline = time.monotonic() + self.options.wait_timeout
            page.goto(self.options.nfce_url_template + key, wait_until="domcontentloaded",
                      timeout=self.options.wait_timeout * 1000)
            clicked = False
            while time.monotonic() < deadline:
                if alerts:
                    raise ValueError("Portal alert: " + alerts[0])
                for frame in page.frames:
                    if frame.is_detached():
                        continue
                    if frame.get_by_text("Acesso Negado", exact=False).first.is_visible():
                        raise ValueError("Acesso Negado")
                    if frame.locator('tr[id^="Item + "] td').count() >= 6:
                        frame.wait_for_load_state("load", timeout=5000)
                        validate_key(frame.locator("body").inner_text(timeout=5000), key)
                        return frame.content()
                    button = frame.locator('input[type=submit][value="Avançar"]').first
                    if not clicked and button.is_visible():
                        button.click(timeout=5000)
                        clicked = True
                        break
                page.wait_for_timeout(300)
            raise TimeoutError("No receipt items found before timeout")
        finally:
            page.close()

    def run(self, key):
        for attempt in range(1, 6):
            try:
                return self.fetch(key)
            except ValueError:
                raise
            except Exception as exc:
                if attempt == 5:
                    raise
                log.warning("NF ending %s attempt %s failed: %s", key[-6:], attempt, exc)
                time.sleep(attempt)
