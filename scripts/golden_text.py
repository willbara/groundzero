"""Label files point at article text by fingerprint, not by copy.

The tracked labels in tests/golden/ carry article ids, outlets and these fingerprints, so the repo holds no
outlet's words. The articles themselves live in local, untracked databases (see tests/golden/README.md). A
fingerprint lets a script check that a database is the one a label file was made on, and that a quoted
span is still where the label says.
"""
from __future__ import annotations

import hashlib


def fingerprint(text: str | None) -> str:
    """16 hex characters of the SHA-256 of the text with its whitespace collapsed."""
    return hashlib.sha256(" ".join((text or "").split()).encode()).hexdigest()[:16]


def span_ref(doc: str, quote: str) -> dict:
    """Where `quote` sits in `doc` (both already folded the same way): offset, length and a fingerprint of it."""
    at = doc.find(quote)
    if at < 0:
        raise ValueError("the quote is not in the document")
    return {"at": at, "len": len(quote), "sha": fingerprint(quote)}


def span_text(doc: str, ref: dict) -> str:
    return doc[ref["at"]:ref["at"] + ref["len"]]


def span_holds(doc: str, ref: dict) -> bool:
    """Whether the words at the labelled place are the words that were labelled."""
    return fingerprint(span_text(doc, ref)) == ref["sha"]
