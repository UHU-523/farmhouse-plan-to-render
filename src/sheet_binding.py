"""PDF page binding helpers used by the standalone plan parsers.

The original workbench keeps these helpers inside ``review_evidence.py``, which
also drags in the whole drawing-review subsystem.  The standalone tools only
need the page digest check, so it lives here without those dependencies.
"""
from __future__ import annotations

from hashlib import sha256
import json

import pymupdf


def page_stamp(page):
    """Render the same small grayscale preview used by the review page check."""
    scale = 540 / max(page.rect.width, page.rect.height)
    bmp = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csGRAY, alpha=False)
    return sha256(bmp.samples).hexdigest()


def digest(payload):
    return sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False,
                             separators=(',', ':')).encode()).hexdigest()


def bound_pages_current(emb, stamps):
    evidence = emb.get('evidence')
    return (isinstance(evidence, dict) and evidence.get('stamps') == stamps
            and emb.get('evidence_digest') == digest({k: v for k, v in emb.items() if k != 'evidence_digest'}))