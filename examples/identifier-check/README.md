# Exact identifier fixture

`record.json` is a fictional Crossref-shaped response for `10.1234/example`.
It is not a real paper or a source of research findings.

`tests/test_capture.py` uses synthetic Crossref and Atom responses to require
the requested DOI/version, reject a different one, recover original bytes,
and prevent HTML from being recorded as PDF full text. No network is used.
