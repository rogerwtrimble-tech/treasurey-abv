"""
labelcheck.server
MCP server exposing TTB label-verification tools.

Run (stdio transport, the standard for local MCP clients):
    python -m labelcheck.server
or via the MCP CLI:
    mcp run labelcheck/server.py

Tools:
    extract_label_text  - OCR only, returns raw text from a label image
    verify_label        - verify one label image against application fields
    verify_batch        - verify a whole directory / list of labels (Janet's
                          200-300 application bulk-importer scenario)
    get_required_warning - returns the verbatim mandated warning statement
"""

from __future__ import annotations

import glob
import os
from typing import Optional

from mcp.server.fastmcp import FastMCP

from labelcheck.engine import (
    GOVERNMENT_WARNING_BODY,
    GOVERNMENT_WARNING_PREFIX,
    ocr_image,
    verify,
)

mcp = FastMCP(
    "ttb-labelcheck",
    instructions=(
        "Tools for verifying alcohol beverage label images against TTB COLA "
        "application data. Results are tri-state per field: PASS, REVIEW "
        "(human judgment needed), FAIL."
    ),
)


def _require_image(path: str) -> None:
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Label image not found: {path}")


@mcp.tool()
def extract_label_text(image_path: str) -> str:
    """OCR a label image and return its raw text. Useful for pre-filling
    application fields or debugging a verification result."""
    _require_image(image_path)
    return ocr_image(image_path)


@mcp.tool()
def verify_label(
    image_path: str,
    brand_name: str,
    class_type: Optional[str] = None,
    alcohol_content: Optional[float] = None,
    net_contents: Optional[str] = None,
    origin: Optional[str] = None,
    bottler: Optional[str] = None,
) -> dict:
    """Verify a single label image against COLA application fields.

    Args:
        image_path: path to the label image (png/jpg).
        brand_name: brand name exactly as filed on the application.
        class_type: class/type designation, e.g. "Kentucky Straight Bourbon Whiskey".
        alcohol_content: ABV as a number, e.g. 45 for "45% Alc./Vol.".
        net_contents: e.g. "750 mL".
        origin: country-of-origin statement for imports.
        bottler: bottler/producer name and address line.

    Returns a report: overall status, per-field results with match scores,
    notes for the reviewing agent, OCR excerpt, and elapsed milliseconds.
    """
    _require_image(image_path)
    application = {
        "brand_name": brand_name,
        "class_type": class_type,
        "alcohol_content": alcohol_content,
        "net_contents": net_contents,
        "origin": origin,
        "bottler": bottler,
    }
    return verify(image_path, application).to_dict()


@mcp.tool()
def verify_batch(applications: list[dict]) -> dict:
    """Verify many labels in one call (peak-season bulk uploads).

    Args:
        applications: list of objects, each with the same keys as
            verify_label ("image_path", "brand_name", optional fields).

    Returns a summary (counts by status) plus the individual reports,
    ordered worst-first so agents triage FAILs immediately.
    """
    reports = []
    for app in applications:
        path = app.get("image_path", "")
        try:
            _require_image(path)
            rep = verify(path, app).to_dict()
        except Exception as exc:  # keep the batch going on bad inputs
            rep = {"overall": "FAIL", "fields": [],
                   "error": str(exc), "elapsed_ms": 0, "ocr_excerpt": ""}
        rep["image_path"] = path
        rep["brand_name"] = app.get("brand_name", "")
        reports.append(rep)

    order = {"FAIL": 0, "REVIEW": 1, "PASS": 2}
    reports.sort(key=lambda r: order.get(r["overall"], 0))
    summary = {s: sum(1 for r in reports if r["overall"] == s)
               for s in ("PASS", "REVIEW", "FAIL")}
    return {"summary": summary, "total": len(reports), "reports": reports}


@mcp.tool()
def get_required_warning() -> str:
    """Return the verbatim Government Health Warning Statement that must
    appear on every alcohol beverage label (27 CFR Part 16)."""
    return f"{GOVERNMENT_WARNING_PREFIX} {GOVERNMENT_WARNING_BODY}"


@mcp.resource("labelcheck://samples")
def list_sample_labels() -> str:
    """List bundled sample label images."""
    root = os.path.join(os.path.dirname(os.path.dirname(__file__)), "samples")
    files = sorted(glob.glob(os.path.join(root, "*.png")))
    return "\n".join(files) if files else "No samples found."


if __name__ == "__main__":
    mcp.run()
