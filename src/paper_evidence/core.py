"""Directed Crossref/arXiv capture; no title search or silent identifier fallback."""

from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import __version__

AGENT = f"paper-evidence/{__version__} (+https://github.com/lavallee/flip-papers)"
ARXIV = re.compile(r"(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[a-z]{2})?/\d{7})(?:v[1-9]\d*)?$", re.I)
DOI = re.compile(r"10\.\d{4,9}/[^\s]+$", re.I)
ATOM = "{http://www.w3.org/2005/Atom}"


class CaptureError(ValueError):
    """The requested record could not be captured honestly."""


@dataclass(frozen=True)
class Identifier:
    kind: str
    value: str

    @property
    def url(self):
        prefix = "https://doi.org/" if self.kind == "doi" else "https://arxiv.org/abs/"
        return prefix + quote(self.value, safe="/")


def identify(target: str) -> Identifier:
    if not isinstance(target, str):
        raise CaptureError("identifier must be text")
    value = target.strip()
    if value.lower().startswith(("http://", "https://")):
        try:
            parts = urlsplit(value)
            port = parts.port
        except ValueError as exc:
            raise CaptureError("malformed identifier URL") from exc
        if parts.username or parts.password or port not in (None, 80, 443):
            raise CaptureError("identifier URLs cannot contain credentials or custom ports")
        if parts.hostname in ("doi.org", "dx.doi.org"):
            if parts.query or parts.fragment:
                raise CaptureError("DOI URL query or fragment is ambiguous; percent-encode identifier characters")
            value = unquote(parts.path.lstrip("/"))
        elif parts.hostname in ("arxiv.org", "www.arxiv.org", "export.arxiv.org"):
            match = re.fullmatch(r"/(?:abs|pdf)/(.+)", parts.path)
            if not match:
                raise CaptureError("expected an arXiv abstract or PDF URL")
            value = match[1].removesuffix(".pdf")
        else:
            raise CaptureError("expected a DOI or arXiv identifier URL")
    prefix = re.match(r"^(doi|arxiv):\s*", value, flags=re.I)
    declared = prefix[1].lower() if prefix else None
    value = value[prefix.end():] if prefix else value
    if DOI.fullmatch(value) and declared != "arxiv":
        return Identifier("doi", value.lower())
    if ARXIV.fullmatch(value) and declared != "doi":
        return Identifier("arxiv", value.lower())
    raise CaptureError("expected an exact DOI or arXiv id; title search is not capture")


def _provider_url(url):
    if not isinstance(url, str):
        raise CaptureError("provider URL must be text")
    try:
        parts = urlsplit(url)
        valid = (parts.scheme == "https" and parts.hostname and not parts.username
                 and not parts.password and parts.port in (None, 443))
    except ValueError as exc:
        raise CaptureError("malformed provider URL") from exc
    if not valid:
        raise CaptureError("provider URL must use HTTPS without credentials or custom ports")
    return parts


class HTTPSRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _provider_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Client:
    """One-document HTTP client with bounded responses and per-client pacing."""

    def __init__(self, timeout=30.0, max_bytes=50_000_000, opener=None):
        if not math.isfinite(timeout) or timeout <= 0 or max_bytes <= 0:
            raise CaptureError("timeout must be finite and positive; byte limit must be positive")
        self.timeout, self.max_bytes = timeout, max_bytes
        self.opener = opener or build_opener(HTTPSRedirects()).open
        self.last_arxiv = 0.0

    def get(self, url):
        parts = _provider_url(url)
        if parts.hostname == "arxiv.org" or parts.hostname.endswith(".arxiv.org"):
            time.sleep(max(0, 3 - (time.monotonic() - self.last_arxiv)))
            self.last_arxiv = time.monotonic()
        try:
            with self.opener(Request(url, headers={"User-Agent": AGENT, "Accept-Encoding": "identity"}), timeout=self.timeout) as r:
                _provider_url(r.geturl())
                encoding = r.headers.get("Content-Encoding", "identity").strip().lower()
                if encoding not in ("", "identity"):
                    raise CaptureError("provider returned an unsupported content encoding")
                declared = r.headers.get("Content-Length")
                if declared is not None:
                    if not re.fullmatch(r"[0-9]+", declared.strip()):
                        raise CaptureError("provider returned an invalid Content-Length")
                    try:
                        declared = int(declared)
                    except ValueError as exc:
                        raise CaptureError("provider returned an invalid Content-Length") from exc
                    if declared > self.max_bytes:
                        raise CaptureError("response exceeded the configured byte limit")
                body = r.read(self.max_bytes + 1)
                if len(body) > self.max_bytes:
                    raise CaptureError("response exceeded the configured byte limit")
                if declared is not None and len(body) != declared:
                    raise CaptureError("provider returned an incomplete response")
                if not body:
                    raise CaptureError("provider returned an empty response")
                return body, r.geturl(), r.headers.get_content_type()
        except HTTPError as e:
            raise CaptureError(f"provider returned HTTP {e.code}; no record substituted") from e
        except (URLError, TimeoutError, OSError, HTTPException) as e:
            raise CaptureError("provider request failed; no record substituted") from e


def _raw(body, url, mime):
    # This is an explicit byte container, not a claim of untransformed JSON text.
    return {"url": url, "mime": mime, "sha256": hashlib.sha256(body).hexdigest(),
            "encoding": "base64", "body": base64.b64encode(body).decode("ascii")}


def _json(body):
    try:
        value = json.loads(body)
    except (ValueError, UnicodeDecodeError) as e:
        raise CaptureError("provider did not return valid JSON") from e
    if not isinstance(value, dict):
        raise CaptureError("provider JSON is not a record object")
    return value


def _arxiv_record(body, requested):
    if re.search(br"<!\s*(?:DOCTYPE|ENTITY)", body.replace(b"\x00", b""), re.I):
        raise CaptureError("arXiv Atom must not contain DTD or entity declarations")
    try:
        root = ET.fromstring(body)
        if root.tag != ATOM + "feed":
            raise CaptureError("arXiv response is not an Atom feed")
        entries = root.findall(ATOM + "entry")
    except ET.ParseError as e:
        raise CaptureError("arXiv did not return valid Atom") from e
    if len(entries) != 1:
        raise CaptureError("arXiv must return exactly one matching entry")
    entry = entries[0]
    actual = identify(entry.findtext(ATOM + "id", ""))
    if actual.kind != "arxiv":
        raise CaptureError("arXiv returned a non-arXiv identifier")
    pinned = re.search(r"v\d+$", requested.value)
    same = actual.value == requested.value if pinned else (
        re.sub(r"v\d+$", "", actual.value) == requested.value
    )
    if not same:
        raise CaptureError("arXiv returned a different identifier or version")
    title = " ".join(entry.findtext(ATOM + "title", "").split())
    if not title:
        raise CaptureError("arXiv entry has no title")
    return {"provider": "arxiv", "identifier": "arxiv:" + actual.value,
            "requested_identifier": "arxiv:" + requested.value, "canonical_url": actual.url,
            "title": title, "authors": [a.findtext(ATOM + "name", "")
                                         for a in entry.findall(ATOM + "author")],
            "abstract": entry.findtext(ATOM + "summary", "").strip(),
            "published": entry.findtext(ATOM + "published"),
            "updated": entry.findtext(ATOM + "updated")}, "https://arxiv.org/pdf/" + actual.value


def capture(target, client=None, *, full_text=False, email=None, require_full_text=False):
    """Return (record, original-response containers, PDF or None).

    Identifier validation applies to provider metadata. A linked PDF still needs
    human inspection to establish that its contents support a particular claim.
    """
    requested = identify(target)
    if (full_text or require_full_text) and email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise CaptureError("Unpaywall requires a valid contact email")
    client = client or Client()
    raw = []

    def get(url):
        body, final, mime = client.get(url)
        raw.append(_raw(body, final, mime))
        return body

    pdf_url = None
    if requested.kind == "arxiv":
        body = get("https://export.arxiv.org/api/query?" + urlencode({"id_list": requested.value}))
        record, pdf_url = _arxiv_record(body, requested)
    else:
        body = get("https://api.crossref.org/works/" + quote(requested.value, safe=""))
        work = _json(body).get("message")
        if not isinstance(work, dict) or str(work.get("DOI", "")).lower() != requested.value:
            raise CaptureError("Crossref returned a different or missing DOI")
        titles = work.get("title")
        if not isinstance(titles, list) or not titles or not isinstance(titles[0], str) or not titles[0].strip():
            raise CaptureError("Crossref record has no title")
        record = {"provider": "crossref", "identifier": "doi:" + requested.value,
                  "requested_identifier": "doi:" + requested.value, "canonical_url": requested.url,
                  "title": titles[0], "authors": work.get("author", []),
                  "published": work.get("published"), "type": work.get("type"),
                  "license": work.get("license", []), "relation": work.get("relation", {}),
                  "update_to": work.get("update-to", [])}
        if (full_text or require_full_text) and email:
            # Do not retain the contact email in response URLs.
            url = "https://api.unpaywall.org/v2/" + quote(requested.value, safe="")
            body, _, mime = client.get(url + "?" + urlencode({"email": email}))
            raw.append(_raw(body, url, mime))
            oa = _json(body)
            if str(oa.get("doi", "")).lower() != requested.value:
                raise CaptureError("Unpaywall returned a different or missing DOI")
            location = oa.get("best_oa_location")
            if location is None:
                location = {}
            if not isinstance(location, dict):
                raise CaptureError("Unpaywall location is malformed")
            pdf_url = location.get("url_for_pdf")
            if pdf_url is not None:
                _provider_url(pdf_url)
            record["open_access_location"] = location

    pdf = None
    record["status"] = "metadata-only"
    if full_text or require_full_text:
        if pdf_url:
            body, final, mime = client.get(pdf_url)
            if not body.lstrip().startswith(b"%PDF-"):
                raise CaptureError("full-text endpoint returned non-PDF bytes; refusing false full text")
            pdf = body
            record["status"] = "full-text"
            record["full_text"] = {"url": final, "mime": mime,
                                   "sha256": hashlib.sha256(body).hexdigest(),
                                   "identity_basis": "provider-linked; PDF content not independently verified"}
        else:
            record["full_text_unavailable"] = (
                "No Unpaywall PDF location returned" if email
                else "DOI full-text lookup requires a contact email for Unpaywall"
            )
    if require_full_text and pdf is None:
        raise CaptureError("full text required but only metadata is available")
    record["schema"] = "paper-evidence/1"
    return record, raw, pdf
