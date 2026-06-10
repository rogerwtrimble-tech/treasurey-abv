"""
labelcheck.engine
Deterministic verification core: OCR a label image, then compare extracted
text against the COLA application fields.

Design decisions (mapped to stakeholder constraints):
  * Fully local pipeline (Tesseract OCR) -> works behind the TTB firewall,
    no outbound ML endpoints, sub-second per label on commodity hardware.
  * Tri-state results (PASS / REVIEW / FAIL) -> encodes Dave's "judgment"
    cases: STONE'S THROW vs Stone's Throw is REVIEW, not FAIL.
  * Government warning is checked verbatim per 27 CFR Part 16, including
    the all-caps "GOVERNMENT WARNING:" prefix (Jenny's title-case catch).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Optional

import pytesseract
from PIL import Image, ImageOps, ImageFilter
from rapidfuzz import fuzz

# --------------------------------------------------------------------------
# Regulatory constants
# --------------------------------------------------------------------------

GOVERNMENT_WARNING_PREFIX = "GOVERNMENT WARNING:"

GOVERNMENT_WARNING_BODY = (
    "(1) According to the Surgeon General, women should not drink alcoholic "
    "beverages during pregnancy because of the risk of birth defects. "
    "(2) Consumption of alcoholic beverages impairs your ability to drive a "
    "car or operate machinery, and may cause health problems."
)

# Thresholds for fuzzy text matching (token-level, case-insensitive)
EXACT_THRESHOLD = 97      # >= : PASS
REVIEW_THRESHOLD = 80     # >= : REVIEW (human judgment) ; below: FAIL

ABV_TOLERANCE = 0.0       # ABV must match exactly (regulated value)

ML_PER_UNIT = {
    "ml": 1.0, "milliliter": 1.0, "milliliters": 1.0,
    "cl": 10.0, "l": 1000.0, "liter": 1000.0, "liters": 1000.0,
    "oz": 29.5735, "fl oz": 29.5735,
}


class Status(str, Enum):
    PASS = "PASS"
    REVIEW = "REVIEW"
    FAIL = "FAIL"
    NOT_CHECKED = "NOT_CHECKED"


@dataclass
class FieldResult:
    field: str
    status: Status
    expected: Optional[str]
    found: Optional[str]
    score: Optional[float]
    note: str = ""


@dataclass
class VerificationReport:
    overall: Status
    elapsed_ms: int
    fields: list[FieldResult] = field(default_factory=list)
    ocr_excerpt: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d["overall"] = self.overall.value
        for f in d["fields"]:
            f["status"] = f["status"].value if isinstance(f["status"], Status) else f["status"]
        return d


# --------------------------------------------------------------------------
# OCR
# --------------------------------------------------------------------------

def _preprocess(img: Image.Image) -> Image.Image:
    """Light, fast cleanup for imperfect photos (Jenny's stretch goal):
    grayscale -> autocontrast -> upscale small images -> mild sharpen."""
    img = ImageOps.exif_transpose(img)
    img = img.convert("L")
    img = ImageOps.autocontrast(img)
    if max(img.size) < 1200:
        scale = 1200 / max(img.size)
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    return img.filter(ImageFilter.SHARPEN)


def ocr_image(path: str) -> str:
    """Returns the raw OCR text for a label image."""
    with Image.open(path) as img:
        prepared = _preprocess(img)
    return pytesseract.image_to_string(prepared, config="--psm 4")


# --------------------------------------------------------------------------
# Normalization helpers
# --------------------------------------------------------------------------

def _squash(text: str) -> str:
    """Collapse whitespace; keep case (case matters for the warning check)."""
    return re.sub(r"\s+", " ", text).strip()


def _norm(text: str) -> str:
    """Case/whitespace/punctuation-insensitive form for fuzzy comparisons."""
    text = text.upper()
    text = re.sub(r"[^A-Z0-9% ]+", " ", text)
    return _squash(text)


def _parse_abv(text: str) -> Optional[float]:
    """Pull an ABV percentage out of arbitrary text. Handles '45% Alc./Vol.',
    'ALC. 13.5% BY VOL.', 'Alc 40 % vol', etc."""
    patterns = [
        r"(\d{1,2}(?:[.,]\d{1,2})?)\s*%\s*ALC",
        r"ALC[^0-9]{0,12}(\d{1,2}(?:[.,]\d{1,2})?)\s*%",
        r"(\d{1,2}(?:[.,]\d{1,2})?)\s*%\s*(?:ALCOHOL|BY\s+VOL|VOL)",
    ]
    up = text.upper()
    for pat in patterns:
        m = re.search(pat, up)
        if m:
            return float(m.group(1).replace(",", "."))
    return None


def _parse_net_contents(text: str) -> Optional[float]:
    """Return net contents normalized to milliliters."""
    up = text.upper().replace("ML", " ML ")
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(FL\s*OZ|ML|CL|L|LITERS?|MILLILITERS?|OZ)\b", up)
    if not m:
        return None
    qty = float(m.group(1).replace(",", "."))
    unit = re.sub(r"\s+", " ", m.group(2).lower()).strip()
    return qty * ML_PER_UNIT.get(unit, float("nan"))


# --------------------------------------------------------------------------
# Field checks
# --------------------------------------------------------------------------

def _check_text_field(name: str, expected: str, ocr_text: str) -> FieldResult:
    """Fuzzy presence check of an application text field within the OCR text."""
    score = fuzz.partial_ratio(_norm(expected), _norm(ocr_text))
    if score >= EXACT_THRESHOLD:
        status, note = Status.PASS, ""
    elif score >= REVIEW_THRESHOLD:
        status = Status.REVIEW
        note = "Close but inexact match (possible casing/punctuation variance) — agent judgment required."
    else:
        status, note = Status.FAIL, "Field not found on label."
    return FieldResult(name, status, expected, None, round(float(score), 1), note)


def _check_abv(expected_abv: float, ocr_text: str) -> FieldResult:
    found = _parse_abv(ocr_text)
    if found is None:
        return FieldResult("alcohol_content", Status.FAIL, f"{expected_abv}%", None, None,
                           "No alcohol content detected on label.")
    if abs(found - expected_abv) <= ABV_TOLERANCE:
        return FieldResult("alcohol_content", Status.PASS, f"{expected_abv}%", f"{found}%", 100.0)
    return FieldResult("alcohol_content", Status.FAIL, f"{expected_abv}%", f"{found}%", 0.0,
                       f"Label states {found}% but application states {expected_abv}%.")


def _check_net_contents(expected: str, ocr_text: str) -> FieldResult:
    exp_ml = _parse_net_contents(expected)
    found_ml = _parse_net_contents(ocr_text)
    if exp_ml is None:
        return FieldResult("net_contents", Status.REVIEW, expected, None, None,
                           "Could not parse application net-contents value.")
    if found_ml is None:
        return FieldResult("net_contents", Status.FAIL, expected, None, None,
                           "No net contents detected on label.")
    if abs(found_ml - exp_ml) < 0.5:
        return FieldResult("net_contents", Status.PASS, expected, f"{found_ml:g} mL", 100.0)
    return FieldResult("net_contents", Status.FAIL, expected, f"{found_ml:g} mL", 0.0,
                       "Net contents on label do not equal application value.")


def _check_government_warning(ocr_text: str) -> FieldResult:
    """27 CFR Part 16: warning must be verbatim and the prefix must be in
    capital letters. OCR noise is tolerated in the body via a high fuzzy bar,
    but the all-caps prefix is enforced literally."""
    squashed = _squash(ocr_text)

    prefix_caps = GOVERNMENT_WARNING_PREFIX in squashed
    prefix_any = re.search(r"government\s+warning\s*:", squashed, re.IGNORECASE) is not None

    body_score = fuzz.partial_ratio(_norm(GOVERNMENT_WARNING_BODY), _norm(squashed))

    if not prefix_any:
        return FieldResult("government_warning", Status.FAIL, GOVERNMENT_WARNING_PREFIX + " …",
                           None, float(body_score), "Government warning statement is missing.")
    if not prefix_caps:
        return FieldResult("government_warning", Status.FAIL, GOVERNMENT_WARNING_PREFIX + " …",
                           "non-capitalized prefix", float(body_score),
                           "'GOVERNMENT WARNING:' must appear in capital letters (found mixed case).")
    if body_score >= EXACT_THRESHOLD:
        return FieldResult("government_warning", Status.PASS,
                           GOVERNMENT_WARNING_PREFIX + " …", "verbatim statement", float(body_score))
    if body_score >= REVIEW_THRESHOLD:
        return FieldResult("government_warning", Status.REVIEW, GOVERNMENT_WARNING_PREFIX + " …",
                           "near-verbatim statement", float(body_score),
                           "Warning text deviates slightly from the mandated wording (or OCR noise) — verify manually.")
    return FieldResult("government_warning", Status.FAIL, GOVERNMENT_WARNING_PREFIX + " …",
                       "altered statement", float(body_score),
                       "Warning wording does not match the mandated statement.")


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------

def verify(image_path: str, application: dict) -> VerificationReport:
    """
    Verify a single label image against COLA application fields.

    application keys (all optional except brand_name):
      brand_name, class_type, alcohol_content (number, % ABV),
      net_contents (e.g. "750 mL"), origin (e.g. "Product of France"),
      bottler (name/address string)
    """
    t0 = time.perf_counter()
    text = ocr_image(image_path)
    results: list[FieldResult] = []

    if application.get("brand_name"):
        results.append(_check_text_field("brand_name", application["brand_name"], text))
    if application.get("class_type"):
        results.append(_check_text_field("class_type", application["class_type"], text))
    if application.get("alcohol_content") is not None:
        results.append(_check_abv(float(application["alcohol_content"]), text))
    if application.get("net_contents"):
        results.append(_check_net_contents(application["net_contents"], text))
    if application.get("origin"):
        results.append(_check_text_field("origin", application["origin"], text))
    if application.get("bottler"):
        results.append(_check_text_field("bottler", application["bottler"], text))

    results.append(_check_government_warning(text))

    statuses = {r.status for r in results}
    overall = (Status.FAIL if Status.FAIL in statuses
               else Status.REVIEW if Status.REVIEW in statuses
               else Status.PASS)

    return VerificationReport(
        overall=overall,
        elapsed_ms=int((time.perf_counter() - t0) * 1000),
        fields=results,
        ocr_excerpt=_squash(text)[:600],
    )
