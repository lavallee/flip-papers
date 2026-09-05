# Tool choices

Assessment date: 2026-09-04. This release implements a narrow exact-record
capture boundary around publisher APIs, with no vendored client code.

| Existing tool | Decision for this release |
|---|---|
| [habanero](https://github.com/sckott/habanero) | Useful Crossref search client. Its `works(ids=...)` route supports exact lookup, but the application still owns raw custody, matching the returned DOI, and distinguishing records from full text. Keep it available for discovery; do not add its broader client dependencies for one endpoint. |
| [arxiv.py](https://github.com/lukasschwab/arxiv.py) | Useful arXiv search and pagination client. Borrow its explicit id-list and paced-request approach. Directed capture needs the original response bytes and a refusal on wrong versions, so use the documented Atom endpoint directly. |
| [Crossref REST](https://github.com/CrossRef/rest-api-doc) | Use exact `/works/{doi}` records and verify `message.DOI`; preserve the response body losslessly. No title-query fallback. |
| [arXiv API](https://info.arxiv.org/help/api/user-manual.html) | Use `id_list`, require exactly one matching entry, and preserve the returned version for unversioned requests. |
| [Unpaywall API implementation](https://github.com/ourresearch/oadoi/blob/master/views.py) and [record output](https://github.com/ourresearch/oadoi/blob/master/pub.py) | Optional provider of an open-access PDF location, with the operator's contact email. Validate its DOI and use `url_for_pdf`; a landing-page URL is not a PDF. |

Habanero and arxiv.py are MIT-licensed; their implementation source and license
were inspected, but none is copied into this package. Client maintenance and
API availability remain separate from demonstrated usefulness here. The APIs
own identity/availability metadata; this package owns the capture contract.

Flip already has a basic `publisher-api` fetcher. Use that when basic retrieval
is sufficient. This adapter adds exact returned-identity checks, lossless API
response retention, optional full-text requirements, and explicit version
records. It has no literature search, citation graph, batch queue, OCR or
automatic truth evaluation. API errors remain visible failures.

The reusable boundary is the `paper_evidence` Python package and
`paper-evidence` command; `flip-papers` adds Flip's envelope. A future mature
client exposing original response bodies can replace the HTTP transport
without changing that boundary. Fixtures validate failure handling, not live
provider availability or scientific correctness.

## Full-text and transport check, 2026-09-05

A directed live capture of arXiv 1706.03762v1 returned a PDF; text-layer
extraction exposed the matching title, version and date on the first page.
This checks that provider path and document identity, not the paper's findings
or general publisher availability. DOI full text via Unpaywall still needs a
real operator contact email for a live trial.

Version 0.1.1 requests identity encoding and refuses truncated declared bodies,
invalid lengths and unsupported encodings before returning capture bytes.
It also translates incomplete HTTP reads into a capture failure. These checks
prevent a plausible PDF prefix from disguising a partial transport; they are
not a substitute for opening and inspecting a PDF.
