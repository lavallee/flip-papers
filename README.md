# flip-papers

Capture an exact DOI or arXiv record and refuse a different returned identifier.
Preserve the requested and resolved version, original API response bytes, and
whether the capture contains full text or only metadata.

`paper-evidence` is a standalone CLI and Python library. `flip-papers` is its
thin [Flip](https://lavallee.github.io/flip/) ([`lavallee/flip`](https://github.com/lavallee/flip))
adapter. Both use Python's standard library; no research framework,
credentials, or database is required for metadata capture.

```sh
uv tool install git+https://github.com/lavallee/flip-papers
paper-evidence doi:10.1038/nphys1170 ./record
paper-evidence arxiv:1706.03762v1 ./paper --require-full-text
```

For DOI full text, supply a real Unpaywall contact email through
`UNPAYWALL_EMAIL` or `--email`. `--full-text` permits a metadata-only result
when no PDF location is available; `--require-full-text` refuses that result.
Truncated declared HTTP bodies and unexpected content encodings are refused.
Provider failures and HTML pretending to be a PDF are errors, not successful
metadata fallbacks. Destinations must be empty. Limits default to 30 seconds
per request and 50 MB per response. This is directed capture, not a batch
harvester; pace separate invocations against each provider's policy.

## Flip integration

Install [Flip](https://lavallee.github.io/flip/) 0.22 or newer separately (`uv tool install flip-notebook`) and configure an explicit lane:

```toml
[fetchers.paper]
papers = "flip-papers {id} {dest} --full-text"

# Recheck may infer web from the canonical URL.
[fetchers.web]
papers = "flip-papers {url} {dest} --full-text"
```

```sh
flip plugin doctor "$(flip-papers --plugin-path)"
flip plugin link "$(flip-papers --plugin-path)"
flip add-source arxiv:1706.03762v1 --kind paper --via papers
flip source recheck P1 --via papers
```

Read and grade the source after capture. Metadata does not establish the
paper's findings. Extract PDFs through your separately configured `flip extract`
lane. The plugin supplies an interpretation skill and capture workflow; it
does not install/configure fetchers or activate hooks.

## What lands

- **Metadata only:** `record.json` contains the normalized record and lossless
  API response containers. Flip records `status: metadata-only`.
- **Full text:** `paper.pdf` holds the provider-linked original bytes.
- **`flip.json`:** Flip provenance plus `paper_evidence.record` and
  `paper_evidence.original_responses`. Original HTTP bodies are explicitly
  base64-encoded with SHA-256, response URL and content type; decode to recover
  the exact received bytes. Standalone mode uses `receipt.json` instead.

There is exactly one non-envelope file in Flip mode, so even a large API
record cannot displace the PDF as the primary source. Retrieval timestamps
live outside that file. Metadata records include the provider's raw response,
so provider metadata changes can trigger a recheck change. A PDF recheck tracks
PDF bytes only: capture a separate metadata source when registry changes matter.

Matching a registry id and recognizing PDF bytes are narrow checks. Read the
document to confirm its identity, version, and support for a claim. The adapter
does not verify scientific findings. Only Crossref DOIs and arXiv identifiers
are supported; other DOI registration agencies are not silently substituted.
Unpaywall contact emails are omitted from retained request URLs; publisher
URLs and provider responses may still contain private/signed data.

## Development

```sh
PYTHONPATH=src python -m unittest discover -s tests -v
flip plugin doctor .
```

Tests target wrong identifiers/versions, metadata/full-text confusion, HTML
substitution, exact response recovery, and unambiguous Flip primary artifacts.
The example is synthetic. See [tool decisions](docs/tool-decisions.md).
MIT licensed. Source documents retain their own terms.

The installed wheel bundles the plugin definitions, license, examples and documentation;
`flip-papers --plugin-path` locates them without a source checkout.
Set `FLIP_TEST_COMMAND=/path/to/flip` when running tests to include an isolated real
Flip capture and unchanged/changed refresh using the checked-in synthetic transport.
This validates custody and routing, not live provider availability.
