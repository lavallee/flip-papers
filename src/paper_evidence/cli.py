"""Standalone paper record capture and a thin Flip envelope adapter."""

import argparse
import json
import os
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from . import __version__
from .core import AGENT, CaptureError, Client, capture


def write_capture(dest, record, raw, pdf, *, flip=False):
    """Commit a capture to an empty directory only after acquisition succeeds."""
    dest = Path(dest)
    if dest.is_symlink() or (dest.exists() and (not dest.is_dir() or any(dest.iterdir()))):
        raise CaptureError("destination must be an empty directory")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".paper-capture-", dir=dest.parent) as directory:
        stage = Path(directory) / "bundle"
        stage.mkdir()
        bundle = {"record": record, "original_responses": raw}
        # Only one content file in Flip mode makes primary selection unambiguous.
        # Ancillary metadata/raw response bytes are retained losslessly in flip.json.
        if pdf is None:
            (stage / "record.json").write_text(json.dumps(bundle, indent=2, ensure_ascii=False) + "\n")
        else:
            (stage / "paper.pdf").write_bytes(pdf)
        envelope = {"paper_evidence": bundle, "captured_at": datetime.now(UTC).isoformat()}
        if flip:
            envelope["flip"] = {
                "title": record["title"], "canonical_url": record["canonical_url"],
                "retrieved_at": envelope["captured_at"], "strategy": "publisher-api",
                "status": record["status"], "backend_ref": record["identifier"],
                "mime": "application/pdf" if pdf is not None else "application/json",
                "user_agent": AGENT,
            }
        (stage / ("flip.json" if flip else "receipt.json")).write_text(
            json.dumps(envelope, indent=2, ensure_ascii=False) + "\n")
        if dest.exists():
            dest.rmdir()
        stage.rename(dest)


def plugin_path():
    installed = Path(__file__).resolve().parent / "plugin"
    if (installed / "flip-plugin.toml").is_file():
        return installed
    checkout = Path(__file__).resolve().parents[2]
    if (checkout / "flip-plugin.toml").is_file():
        return checkout
    raise CaptureError("plugin assets missing; reinstall from a complete wheel")


def main(argv=None, *, flip=False):
    parser = argparse.ArgumentParser(description="Capture an exact DOI/arXiv record; no title fallback.")
    parser.add_argument("target", nargs="?")
    parser.add_argument("dest", type=Path, nargs="?")
    parser.add_argument("--plugin-path", action="store_true")
    parser.add_argument("--full-text", action="store_true", help="also acquire a provider-linked PDF")
    parser.add_argument("--require-full-text", action="store_true", help="fail instead of metadata-only")
    parser.add_argument("--email", default=os.getenv("UNPAYWALL_EMAIL"), help="Unpaywall contact email")
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--max-bytes", type=int, default=50_000_000)
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    try:
        if args.plugin_path:
            print(plugin_path())
            return 0
        if not args.target or args.dest is None:
            parser.error("target and destination are required")
        if args.timeout <= 0 or args.max_bytes <= 0:
            raise CaptureError("timeout and max-bytes must be positive")
        if args.dest.is_symlink() or (args.dest.exists() and (not args.dest.is_dir() or any(args.dest.iterdir()))):
            raise CaptureError("destination must be an empty directory")
        record, raw, pdf = capture(
            args.target, Client(args.timeout, args.max_bytes), full_text=args.full_text,
            email=args.email, require_full_text=args.require_full_text,
        )
        write_capture(args.dest, record, raw, pdf, flip=flip)
    except (CaptureError, OSError) as error:
        print(f"paper-evidence: {error}", file=sys.stderr)
        return 1
    print(f"{record['identifier']}: {record['status']}")
    return 0


def flip_main():
    return main(flip=True)


if __name__ == "__main__":
    raise SystemExit(main())
