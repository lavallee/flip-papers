---
name: paper-evidence
description: Capture a DOI or arXiv paper with exact identifier checks and explicit metadata versus full-text custody.
---

# Paper evidence

1. Follow the notebook contract. Set attribution and start a session before
   capture. Inspect `flip config show` for the explicit papers lane.
2. Obtain an exact DOI or arXiv id. A title search is discovery; confirm the
   intended candidate before `flip add-source ... --kind paper --via papers`.
   Preserve `v1`, `v2`, etc. when the cited version matters.
3. Inspect `flip.json` and its `paper_evidence.record`, including the requested
   and returned identifier. Full-text capture keeps the linked PDF as the one
   primary file; metadata-only capture keeps `record.json` instead.
4. A metadata-only record cannot support an assertion about the paper's
   methods, findings, or exact wording. Acquire full text through an available
   authorized lane or record the remaining acquisition need.
5. Read the PDF's actual title, authors, and version. Exact API identifier
   matching and a PDF signature do not independently validate PDF contents.
   Use `flip extract` with the configured method; inspect quotes and numbers
   against the original.
6. Grade after reading. Keep preprints, publisher records, corrections and
   retractions in their actual evidence roles. No automatic source grading or
   claim verification is performed by this adapter.
7. A PDF-source recheck compares the PDF bytes, not the accompanying metadata.
   Capture a separate metadata-only source if changes to registry relations,
   corrections, or version metadata matter to the question.
8. Run doctor, record remaining limitations, and close the session.

The library and `paper-evidence` CLI also work outside Flip. Installing the
package does not configure fetchers, install extractors, or enable hooks.
