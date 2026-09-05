"""Synthetic provider transport for end-to-end tests; never contacts a provider."""
import json
import sys
from pathlib import Path
from paper_evidence.core import capture
from paper_evidence.cli import write_capture


class FixtureClient:
    def __init__(self, data):
        self.data = data

    def get(self, url):
        if "api.unpaywall.org" in url:
            body = {"doi": self.data["DOI"], "best_oa_location": {"url_for_pdf": "https://example.org/paper.pdf"}}
        elif url == "https://example.org/paper.pdf":
            return self.data["_pdf"].encode(), url, "application/pdf"
        else:
            body = {"message": {key: value for key, value in self.data.items() if not key.startswith("_")}}
        return json.dumps(body).encode(), url, "application/json"


if __name__ == "__main__":
    target, dest, fixture = sys.argv[1:]
    data = json.loads(Path(fixture).read_text())
    record, raw, pdf = capture(target, FixtureClient(data), full_text="_pdf" in data, email="fixture@example.org")
    write_capture(dest, record, raw, pdf, flip=True)
