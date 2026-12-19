import re
from pathlib import Path

from bs4 import BeautifulSoup


def validate_key(text, key):
    match = re.search(r"(?<!\d)(?:[0-9]{4}\s+){10}[0-9]{4}(?!\d)", text)
    if match and "".join(match.group().split()) != key:
        raise ValueError("Receipt key differs from expected NF")


class InvoiceParser:
    def __init__(self, filename, config):
        self.path = Path(config.dir.output_html) / filename
        self.options = config.invoice_parser

    def run(self):
        ident, key = self.path.stem.split("_", 1)
        soup = BeautifulSoup(self.path.read_text(encoding="utf-8"), "html.parser")
        headers = soup.find_all("td", class_=self.options.store_name__class)
        text = "\n".join(node.get_text(" ", strip=True) for node in headers)
        validate_key(text, key)
        store = headers[0].get_text(" ", strip=True) if headers else ""
        date = re.search(r"\b\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2}\b", text)
        codes = soup.find("td", class_=self.options.cnpj_store_state_code__class)
        details = codes.get_text(" ", strip=True) if codes else ""
        cnpj = re.search(r"CNPJ:\s*([\d./-]+)", details, re.I)
        state = re.search(r"Inscrição Estadual:\s*([^\s]+)", details, re.I)
        fields = [ident, store, cnpj[1] if cnpj else "", state[1] if state else "",
                  date[0] if date else "", key]
        return [fields + [td.get_text(" ", strip=True) for td in row.find_all("td")]
                for row in soup.find_all("tr", id=re.compile(r"^Item \+ \d+$"))]
