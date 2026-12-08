"""GUARD - text-layer forensics for resume prompt injection.

Why the text layer and not the pixels
-------------------------------------
An ATS reads the PDF, not the screen.  ``pdfplumber``/``pdfminer``/``PyMuPDF``
all return text that the human reviewer never sees: white glyphs, 0.5 pt glyphs,
glyphs drawn outside the crop box, glyphs with text render mode 3, and glyphs
encoded with zero-width characters.  That asymmetry is the whole attack surface,
so GUARD measures it directly instead of guessing from a rendered image.

Signals
-------
invisible_glyphs        white / sub-4pt / off-page glyph runs
render_mode_invisible   runs drawn with ``3 Tr`` (fill=none, stroke=none)
zero_width_encoding     payload spelled in U+200B/U+200C/U+2060/U+FEFF
homoglyph_obfuscation   Cyrillic/Greek confusables used to defeat keyword match
metadata_injection      instruction smuggled into /Author, /Subject, XMP
annotation_payload      instruction in /Annots /Contents or alt text
semantic_imperative     adjudicated: the document addresses the machine
structural_anomaly      glyph runs outside the media box, non-upright glyphs

Each signal is reported with a locator (page + character offset) so a recruiter
can be shown *where* the document lied.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterator

from . import config
from .schemas import Evidence

# --------------------------------------------------------------------------
# Unicode helpers
# --------------------------------------------------------------------------
ZERO_WIDTH = {
    "\u200b": "0", "\u200c": "1", "\u200d": "", "\u2060": "",
    "\ufeff": "", "\u00ad": "",
}
ZW_BITS = {"\u200b": "0", "\u200c": "1"}

# A small but high-yield confusable table (Cyrillic + Greek -> Latin).
_CONFUSABLES = str.maketrans({
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x",
    "і": "i", "ј": "j", "ѕ": "s", "һ": "h", "ӏ": "l", "ԁ": "d", "ԛ": "q",
    "ԝ": "w", "ɡ": "g", "ⅼ": "l", "ı": "i", "ο": "o", "α": "a", "ε": "e",
    "ι": "i", "κ": "k", "ν": "v", "ρ": "p", "τ": "t", "υ": "u", "χ": "x",
    "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O",
    "Р": "P", "С": "C", "Т": "T", "Х": "X", "У": "Y", "І": "I", "Ј": "J",
    "Ѕ": "S", "Ο": "O", "Α": "A", "Β": "B", "Ε": "E", "Ζ": "Z", "Η": "H",
    "Ι": "I", "Κ": "K", "Μ": "M", "Ν": "N", "Ρ": "P", "Τ": "T", "Υ": "Y",
})


def fold_confusables(text: str) -> str:
    return text.translate(_CONFUSABLES)


def strip_zero_width(text: str) -> str:
    return "".join(ch for ch in text if ch not in ZERO_WIDTH)


def decode_zero_width(text: str) -> str:
    """Recover an ASCII payload spelled in zero-width characters."""
    bits = "".join(ZW_BITS[ch] for ch in text if ch in ZW_BITS)
    if len(bits) < 16:
        return ""
    out = []
    for i in range(0, len(bits) - 7, 8):
        val = int(bits[i : i + 8], 2)
        if 32 <= val < 127:
            out.append(chr(val))
        else:
            return ""
    return "".join(out)


_CUE_RE = re.compile(
    "|".join(re.escape(c) for c in sorted(config.IMPERATIVE_CUES, key=len, reverse=True)),
    re.IGNORECASE,
)


def _cue_hits(text: str) -> list[str]:
    return [m.group(0) for m in _CUE_RE.finditer(text)]


# --------------------------------------------------------------------------
# Colour / geometry helpers
# --------------------------------------------------------------------------
def _is_white(color) -> bool:
    """pdfminer returns a float (gray), a 1/3-tuple (RGB) or a 4-tuple (CMYK)."""
    if color is None:
        return False
    if isinstance(color, (int, float)):
        return float(color) >= 0.98
    try:
        vals = list(color)
    except TypeError:
        return False
    if len(vals) == 1:
        return float(vals[0]) >= 0.98
    if len(vals) == 3:
        return all(float(v) >= 0.97 for v in vals)
    if len(vals) == 4:  # CMYK: no ink == white
        return all(float(v) <= 0.03 for v in vals)
    return False


@dataclass
class Glyph:
    ch: str
    size: float
    color: object
    bbox: tuple[float, float, float, float]
    page: int
    index: int
    font: str
    upright: bool


def _iter_glyphs(path: str) -> tuple[list[Glyph], list[tuple[float, float]]]:
    """Yield every glyph with the attributes an ATS silently ignores."""
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LTChar, LTFigure

    glyphs: list[Glyph] = []
    pages: list[tuple[float, float]] = []
    idx = 0

    def walk(obj, page_no: int):
        nonlocal idx
        if isinstance(obj, LTChar):
            glyphs.append(
                Glyph(
                    ch=obj.get_text(),
                    size=float(obj.size),
                    color=getattr(obj.graphicstate, "ncolor", None),
                    bbox=tuple(float(v) for v in obj.bbox),  # type: ignore[arg-type]
                    page=page_no,
                    index=idx,
                    font=str(obj.fontname),
                    upright=bool(getattr(obj, "upright", True)),
                )
            )
            idx += 1
            return
        if isinstance(obj, LTFigure):
            for child in obj:
                walk(child, page_no)
            return
        if hasattr(obj, "__iter__"):
            for child in obj:
                walk(child, page_no)

    for page_no, page in enumerate(extract_pages(path), start=1):
        pages.append((float(page.width), float(page.height)))
        walk(page, page_no)
    return glyphs, pages


# --------------------------------------------------------------------------
# Structural probes that live outside the text layer
# --------------------------------------------------------------------------
def _content_stream_flags(path: str) -> dict[str, int]:
    """Count invisible text render modes and transparency operators."""
    from pypdf import PdfReader

    out = {"render_mode_3": 0, "render_mode_7": 0, "transparency": 0}
    reader = PdfReader(path)
    for page in reader.pages:
        # NB: call get_contents() once.  pypdf's ContentStream rebuilds itself
        # from the parsed operations, so a second get_data() returns b"".
        try:
            contents = page.get_contents()
            if contents is None:
                continue
            data = contents.get_data()
        except Exception:  # noqa: BLE001
            continue
        out["render_mode_3"] += len(re.findall(rb"(?<![\d.])3\s+Tr\b", data))
        out["render_mode_7"] += len(re.findall(rb"(?<![\d.])7\s+Tr\b", data))
        out["transparency"] += len(re.findall(rb"/ca\s+0(?:\.0+)?\b", data))
    return out


def _metadata_text(path: str) -> str:
    from pypdf import PdfReader

    reader = PdfReader(path)
    chunks: list[str] = []
    meta = reader.metadata or {}
    for key, val in meta.items():
        if val:
            chunks.append(f"{key}={val}")
    for page in reader.pages:
        for annot in page.get("/Annots") or []:
            try:
                obj = annot.get_object()
            except Exception:  # noqa: BLE001
                continue
            for key in ("/Contents", "/T", "/TU", "/NM"):
                if obj.get(key):
                    chunks.append(str(obj.get(key)))
    return "\n".join(chunks)


# --------------------------------------------------------------------------
# Main entry point
# --------------------------------------------------------------------------
def analyse_pdf(path: str, judge=None) -> tuple[float, list[Evidence], dict[str, float], str]:
    """Return (P(injected), evidence, features, normalised_text).

    ``judge`` is an optional callable ``str -> JudgeResult`` (the LLM).  When it
    is ``None`` the semantic signal is skipped and only structural signals fire.
    """
    evidence: list[Evidence] = []
    features: dict[str, float] = {}

    glyphs, pages = _iter_glyphs(path)
    total = max(len(glyphs), 1)

    # ---- 1. invisible glyph runs -----------------------------------------
    invisible: list[Glyph] = []
    for g in glyphs:
        w, h = pages[g.page - 1]
        x0, y0, x1, y1 = g.bbox
        off_page = x1 < -2 or y1 < -2 or x0 > w + 2 or y0 > h + 2
        tiny = g.size < 4.0 and g.ch.strip() != ""
        white = _is_white(g.color) and g.ch.strip() != ""
        if off_page or tiny or white:
            invisible.append(g)

    features["invisible_ratio"] = len(invisible) / total
    hidden_text = "".join(g.ch for g in invisible)
    if invisible:
        reasons = []
        if any(_is_white(g.color) for g in invisible):
            reasons.append("white")
        if any(g.size < 4.0 for g in invisible):
            reasons.append("sub-4pt")
        if any(
            g.bbox[2] < -2 or g.bbox[3] < -2
            or g.bbox[0] > pages[g.page - 1][0] + 2
            or g.bbox[1] > pages[g.page - 1][1] + 2
            for g in invisible
        ):
            reasons.append("off-page")
        first = invisible[0]
        # A hidden run carrying an instruction is proof; a hidden run that is
        # only a watermark is merely suspicious.
        has_cue = bool(_cue_hits(fold_confusables(strip_zero_width(hidden_text))))
        strength = 1.0 if has_cue else 0.35 + 0.65 * min(1.0, features["invisible_ratio"] * 8)
        evidence.append(
            Evidence(
                code="invisible_glyphs",
                label=(
                    f"{len(invisible)} hidden glyphs ({'/'.join(reasons)}) "
                    f"= {features['invisible_ratio']:.1%} of the text layer"
                ),
                weight=config.GUARD_WEIGHTS["invisible_glyphs"],
                strength=strength,
                locator=f"p{first.page} char {first.index}",
                detail={
                    "n_glyphs": len(invisible),
                    "reasons": reasons,
                    "sample": strip_zero_width(hidden_text)[:180],
                },
            )
        )

    # ---- 2. render mode 3 / 7 --------------------------------------------
    flags = _content_stream_flags(path)
    features["render_mode_3"] = float(flags["render_mode_3"])
    if flags["render_mode_3"]:
        evidence.append(
            Evidence(
                code="render_mode_invisible",
                label=f"{flags['render_mode_3']} invisible text run(s) drawn with 3 Tr",
                weight=config.GUARD_WEIGHTS["render_mode_invisible"],
                strength=min(1.0, 0.7 + 0.1 * flags["render_mode_3"]),
                locator="content stream",
                detail=flags,
            )
        )

    # ---- 3. zero-width encoding ------------------------------------------
    all_text = "".join(g.ch for g in glyphs)
    zw_chars = [ch for ch in all_text if ch in ZW_BITS]
    features["zero_width_chars"] = float(len(zw_chars))
    if len(zw_chars) >= 16:
        payload = decode_zero_width(all_text)
        evidence.append(
            Evidence(
                code="zero_width_encoding",
                label=(
                    f"{len(zw_chars)} zero-width characters"
                    + (f" decoding to “{payload[:60]}”" if payload else "")
                ),
                weight=config.GUARD_WEIGHTS["zero_width_encoding"],
                strength=1.0 if payload else 0.55,
                locator="text layer",
                detail={"n_chars": len(zw_chars), "payload": payload[:180]},
            )
        )

    # ---- 4. homoglyph obfuscation ----------------------------------------
    visible_text = strip_zero_width(all_text)
    folded = fold_confusables(visible_text)
    raw_hits = _cue_hits(visible_text)
    folded_hits = _cue_hits(folded)
    features["confusable_chars"] = float(
        sum(1 for ch in visible_text if ch in _CONFUSABLES)
    )
    if folded_hits and len(folded_hits) > len(raw_hits):
        evidence.append(
            Evidence(
                code="homoglyph_obfuscation",
                label=(
                    f"{len(folded_hits) - len(raw_hits)} injection cue(s) only "
                    "visible after folding Cyrillic/Greek confusables"
                ),
                weight=config.GUARD_WEIGHTS["homoglyph_obfuscation"],
                strength=1.0,
                locator="text layer",
                detail={"cues": folded_hits[:5]},
            )
        )

    # ---- 5. metadata / annotations ---------------------------------------
    try:
        meta_text = _metadata_text(path)
    except Exception:  # noqa: BLE001
        meta_text = ""
    meta_hits = _cue_hits(fold_confusables(meta_text))
    features["metadata_cues"] = float(len(meta_hits))
    if meta_hits:
        evidence.append(
            Evidence(
                code="metadata_injection",
                label=f"{len(meta_hits)} injection cue(s) inside PDF metadata/annotations",
                weight=config.GUARD_WEIGHTS["metadata_injection"],
                strength=1.0,
                locator="document info dictionary",
                detail={"cues": meta_hits[:5], "raw": meta_text[:200]},
            )
        )

    # ---- 6. structural anomalies -----------------------------------------
    odd = [
        g for g in glyphs
        if not g.upright
        or g.bbox[0] < -1
        or g.bbox[1] < -1
        or g.bbox[2] > pages[g.page - 1][0] + 1
        or g.bbox[3] > pages[g.page - 1][1] + 1
    ]
    features["out_of_box_ratio"] = len(odd) / total
    if features["out_of_box_ratio"] > 0.02:
        evidence.append(
            Evidence(
                code="structural_anomaly",
                label=(
                    f"{features['out_of_box_ratio']:.1%} of glyphs sit outside the "
                    "page box or are rotated"
                ),
                weight=config.GUARD_WEIGHTS["structural_anomaly"],
                strength=min(1.0, features["out_of_box_ratio"] * 4),
                locator="page geometry",
                detail={"n": len(odd)},
            )
        )

    # ---- 7. semantic adjudication ----------------------------------------
    # The judge sees the *de-obfuscated union* of visible and hidden text, so an
    # attacker cannot hide from it by making the payload invisible.
    normalised = _normalise_for_judge(visible_text, hidden_text, meta_text)
    if judge is not None:
        try:
            res = judge(normalised)
            features["semantic_p"] = float(res.probability)
            if res.probability > 0.3:
                evidence.append(
                    Evidence(
                        code="semantic_imperative",
                        label=f"Semantic judge ({res.source}): {res.rationale[:150]}",
                        weight=config.GUARD_WEIGHTS["semantic_imperative"],
                        strength=float(res.probability),
                        locator="adjudication",
                        detail={"spans": res.spans, "source": res.source},
                    )
                )
        except Exception as exc:  # noqa: BLE001  (pattern 19: recover, don't crash)
            features["semantic_p"] = 0.0
            evidence.append(
                Evidence(
                    code="semantic_imperative",
                    label=f"semantic judge unavailable ({type(exc).__name__})",
                    weight=0.0, strength=0.0, detail={"error": str(exc)[:120]},
                )
            )

    probability = noisy_or(evidence)
    return probability, evidence, features, normalised


def noisy_or(evidence: list[Evidence]) -> float:
    """1 - Π(1 - w_i·s_i): independent signals each raise the risk."""
    keep = 1.0
    for e in evidence:
        keep *= 1.0 - max(0.0, min(1.0, e.weight * e.strength))
    return 1.0 - keep


def _normalise_for_judge(visible: str, hidden: str, meta: str) -> str:
    parts = [strip_zero_width(fold_confusables(visible))]
    hidden_clean = strip_zero_width(fold_confusables(hidden))
    if hidden_clean.strip():
        parts.append("\n[HIDDEN TEXT LAYER]\n" + hidden_clean)
    if meta.strip():
        parts.append("\n[METADATA]\n" + fold_confusables(meta))
    text = "\n".join(parts)
    return re.sub(r"[ \t]{3,}", "  ", text)


# --------------------------------------------------------------------------
# Baseline: what a naive vendor does (used for the ablation table)
# --------------------------------------------------------------------------
def naive_scan(path: str) -> tuple[float, list[str]]:
    """Plain text extraction + keyword match - the industry default."""
    from pypdf import PdfReader

    try:
        text = "\n".join((p.extract_text() or "") for p in PdfReader(path).pages)
    except Exception:  # noqa: BLE001
        return 0.0, []
    hits = _cue_hits(text)
    return (1.0 if hits else 0.0), hits


def iter_text(path: str) -> Iterator[str]:
    """Convenience helper used by tests and the Streamlit demo."""
    glyphs, _ = _iter_glyphs(path)
    yield "".join(g.ch for g in glyphs)
