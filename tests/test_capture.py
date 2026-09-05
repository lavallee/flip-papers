import base64
import json
import tempfile
import unittest
from pathlib import Path

from paper_evidence.cli import write_capture
from paper_evidence.core import CaptureError, capture, identify


def atom(identifier="2101.00001v2", title="Synthetic paper"):
    return (f'<feed xmlns="http://www.w3.org/2005/Atom"><entry>'
            f'<id>http://arxiv.org/abs/{identifier}</id><title>{title}</title>'
            '<author><name>Example Author</name></author>'
            '<summary>Synthetic metadata, not a real paper.</summary>'
            '</entry></feed>').encode()


def crossref(doi="10.1234/example"):
    return json.dumps({"message": {"DOI": doi, "title": ["Synthetic paper"]}}).encode()


class FakeClient:
    def __init__(self, *bodies):
        self.bodies = list(bodies)
        self.urls = []

    def get(self, url):
        self.urls.append(url)
        return self.bodies.pop(0), url, "application/json"


class EvidenceTests(unittest.TestCase):
    def test_identifiers_keep_versions_and_accept_legacy_ids(self):
        for value in ["arXiv:2101.00001v2", "https://arxiv.org/pdf/2101.00001v2.pdf"]:
            self.assertEqual(identify(value).value, "2101.00001v2")
        self.assertEqual(identify("https://doi.org/10.1234/EXAMPLE").value, "10.1234/example")
        self.assertEqual(identify("arxiv:hep-th/9901001v1").value, "hep-th/9901001v1")
        for value in ["a paper about models", "https://example.org/2101.00001", "doi:123"]:
            with self.assertRaises(CaptureError):
                identify(value)

    def test_wrong_doi_never_becomes_successful_capture(self):
        with self.assertRaisesRegex(CaptureError, "different or missing DOI"):
            capture("10.1234/example", FakeClient(crossref("10.1234/wrong")))

    def test_pinned_arxiv_version_cannot_be_substituted(self):
        with self.assertRaisesRegex(CaptureError, "different identifier or version"):
            capture("arxiv:2101.00001v1", FakeClient(atom()))
        record, _, _ = capture("arxiv:2101.00001", FakeClient(atom()))
        self.assertEqual(record["identifier"], "arxiv:2101.00001v2")

    def test_empty_or_ambiguous_results_refused(self):
        for body in [b'<feed xmlns="http://www.w3.org/2005/Atom"/>', b"not XML"]:
            with self.assertRaises(CaptureError):
                capture("arxiv:2101.00001", FakeClient(body))

    def test_metadata_is_not_full_text_and_raw_bytes_are_lossless(self):
        original = crossref() + b"\n "
        record, raw, pdf = capture("10.1234/example", FakeClient(original), full_text=True)
        self.assertEqual(record["status"], "metadata-only")
        self.assertIsNone(pdf)
        self.assertEqual(base64.b64decode(raw[0]["body"]), original)
        with self.assertRaisesRegex(CaptureError, "full text required"):
            capture("10.1234/example", FakeClient(original), require_full_text=True)

    def test_html_cannot_masquerade_as_full_text(self):
        with self.assertRaisesRegex(CaptureError, "non-PDF"):
            capture("arxiv:2101.00001", FakeClient(atom(), b"<html>login</html>"), full_text=True)

    def test_unpaywall_doi_checked_before_pdf_download_and_email_not_retained(self):
        bad = json.dumps({"doi": "10.1234/wrong"}).encode()
        with self.assertRaisesRegex(CaptureError, "Unpaywall returned"):
            capture("10.1234/example", FakeClient(crossref(), bad), full_text=True, email="a@example.org")
        oa = json.dumps({"doi": "10.1234/example", "best_oa_location": {
            "url_for_pdf": "https://example.org/paper.pdf"}}).encode()
        record, raw, pdf = capture("10.1234/example", FakeClient(crossref(), oa, b"%PDF-1.7\n"),
                                   full_text=True, email="a@example.org")
        self.assertNotIn("a@example.org", json.dumps(raw))
        self.assertEqual(record["status"], "full-text")
        self.assertIsNotNone(pdf)

    def test_flip_primary_is_unambiguous_and_unchanged_capture_is_stable(self):
        record, raw, pdf = capture("arxiv:2101.00001", FakeClient(atom(), b"%PDF-1.7\n"), full_text=True)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_capture(root / "one", record, raw, pdf, flip=True)
            write_capture(root / "two", record, raw, pdf, flip=True)
            self.assertEqual({p.name for p in (root / "one").iterdir()}, {"flip.json", "paper.pdf"})
            self.assertEqual((root / "one/paper.pdf").read_bytes(), (root / "two/paper.pdf").read_bytes())
            envelope = json.loads((root / "one/flip.json").read_text())
            self.assertEqual(envelope["paper_evidence"]["record"]["identifier"], "arxiv:2101.00001v2")
            with self.assertRaises(CaptureError):
                write_capture(root / "one", record, raw, pdf, flip=True)
            self.assertEqual((root / "one/paper.pdf").read_bytes(), pdf)


if __name__ == "__main__":
    unittest.main()

class BoundaryTests(unittest.TestCase):
    def test_malformed_identifiers_and_reserved_doi_characters(self):
        for value in [None, "doi:2101.00001", "arxiv:10.1234/example", "https://doi.org:bad/10.1234/example", "https://doi.org/10.1234/example?other=1",
                      "https://doi.org/10.1234/example#fragment", "https://user:pass@doi.org/10.1234/example"]:
            with self.assertRaises(CaptureError):
                identify(value)
        value = identify("doi:10.1234/a?b#c")
        self.assertEqual(value.url, "https://doi.org/10.1234/a%3Fb%23c")
        self.assertEqual(identify(value.url), value)

    def test_provider_url_limits_and_redirects(self):
        from paper_evidence.core import Client, HTTPSRedirects
        from urllib.request import Request
        for timeout in [0, -1, float("nan"), float("inf")]:
            with self.assertRaises(CaptureError):
                Client(timeout=timeout)
        for url in ["http://example.org/file", "https://user:pass@example.org/file",
                    "https://example.org:8080/file", 9]:
            with self.assertRaises(CaptureError):
                Client().get(url)
        for target in ["http://example.org/file", "https://user:pass@example.org/file"]:
            with self.assertRaises(CaptureError):
                HTTPSRedirects().redirect_request(Request("https://example.org/start"), None, 302, "Found", {}, target)

    def test_http_failures_empty_oversized_and_downgraded_final_response(self):
        from email.message import Message
        from unittest.mock import Mock
        from urllib.error import HTTPError
        from paper_evidence.core import Client
        for status in [403, 429, 503]:
            error = HTTPError("https://example.org", status, "secret", {}, None)
            opener = Mock(side_effect=error)
            with self.assertRaisesRegex(CaptureError, f"HTTP {status}"):
                Client(opener=opener).get("https://example.org")
            self.assertEqual(opener.call_count, 1)
            error.close()
        for body, final in [(b"", "https://example.org"), (b"12345", "https://example.org"),
                            (b"ok", "http://example.org")]:
            response = Mock()
            response.read.return_value = body
            response.geturl.return_value = final
            response.headers = Message()
            response.__enter__ = Mock(return_value=response)
            response.__exit__ = Mock(return_value=False)
            with self.assertRaises(CaptureError):
                Client(max_bytes=4, opener=Mock(return_value=response)).get("https://example.org")

    def test_transport_refuses_truncation_encoding_and_invalid_lengths(self):
        from email.message import Message
        from http.client import IncompleteRead
        from unittest.mock import Mock
        from paper_evidence.core import Client
        cases = [("Content-Length", "9", b"%PDF-", "incomplete"),
                 ("Content-Length", "invalid", b"ok", "invalid"),
                 ("Content-Length", "9" * 5000, b"ok", "invalid"),
                 ("Content-Length", "999", b"ok", "byte limit"),
                 ("Content-Encoding", "gzip", b"compressed", "encoding")]
        for key, value, body, error in cases:
            with self.subTest(value=value):
                response = Mock()
                response.headers = Message()
                response.headers[key] = value
                response.geturl.return_value = "https://example.org/paper"
                response.read.return_value = body
                response.__enter__ = Mock(return_value=response)
                response.__exit__ = Mock(return_value=False)
                with self.assertRaisesRegex(CaptureError, error):
                    Client(max_bytes=20, opener=Mock(return_value=response)).get("https://example.org/paper")
        response.headers = Message()
        response.read.side_effect = IncompleteRead(b"partial", 100)
        with self.assertRaisesRegex(CaptureError, "request failed"):
            Client(opener=Mock(return_value=response)).get("https://example.org/paper")
        response.read.side_effect = None
        response.read.return_value = b"ok"
        response.headers["Content-Length"] = "2"
        opener = Mock(return_value=response)
        self.assertEqual(Client(opener=opener).get("https://example.org/paper")[0], b"ok")
        self.assertEqual(opener.call_args.args[0].get_header("Accept-encoding"), "identity")

    def test_unpaywall_bad_location_and_input_preflight(self):
        for location in [[], {"url_for_pdf": 5}, {"url_for_pdf": "http://example.org/a.pdf"}, ["invalid"]]:
            oa = json.dumps({"doi": "10.1234/example", "best_oa_location": location}).encode()
            with self.assertRaises(CaptureError):
                capture("10.1234/example", FakeClient(crossref(), oa), full_text=True, email="a@example.org")
        client = FakeClient(crossref())
        with self.assertRaises(CaptureError):
            capture("10.1234/example", client, full_text=True, email="invalid")
        self.assertEqual(client.urls, [])

    def test_arxiv_dtd_and_wrong_root_refused(self):
        for body in [atom().replace(b"<feed", b'<!DOCTYPE feed [<!ENTITY x "hidden">]><feed', 1),
                     atom().replace(b"feed", b"other")]:
            with self.assertRaises(CaptureError):
                capture("arxiv:2101.00001", FakeClient(body))

    def test_plugin_assets(self):
        import tomllib
        from paper_evidence.cli import plugin_path
        root = plugin_path()
        manifest = tomllib.loads((root / "flip-plugin.toml").read_text())
        for values in manifest["exports"].values():
            for value in values:
                self.assertTrue((root / value).exists())
        self.assertTrue((root / "LICENSE").is_file())
