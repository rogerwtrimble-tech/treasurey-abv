"""
Generates three original sample label images into ./samples:

  1. old_tom_bourbon.png    - fully compliant distilled-spirits label
  2. coastal_pine_gin.png   - ABV mismatch + title-case warning prefix (FAIL)
  3. silver_creek_wine.png  - warning statement missing entirely (FAIL)

Pure PIL rendering: deterministic, no external assets, firewall-safe.
"""

from __future__ import annotations

import os
from PIL import Image, ImageDraw, ImageFont

OUT = os.path.join(os.path.dirname(__file__), "samples")
os.makedirs(OUT, exist_ok=True)

FONT_DIR = "/usr/share/fonts/truetype/dejavu"
F_BOLD = os.path.join(FONT_DIR, "DejaVuSerif-Bold.ttf")
F_SERIF = os.path.join(FONT_DIR, "DejaVuSerif.ttf")
F_SANS = os.path.join(FONT_DIR, "DejaVuSans.ttf")
F_SANS_B = os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf")

WARNING_PREFIX = "GOVERNMENT WARNING:"
WARNING_BODY = (
    "(1) According to the Surgeon General, women should not drink alcoholic "
    "beverages during pregnancy because of the risk of birth defects. "
    "(2) Consumption of alcoholic beverages impairs your ability to drive a "
    "car or operate machinery, and may cause health problems."
)


def _wrap(draw, text, font, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if draw.textlength(trial, font=font) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _center(draw, y, text, font, width, fill):
    x = (width - draw.textlength(text, font=font)) / 2
    draw.text((x, y), text, font=font, fill=fill)
    return y + font.size + 14


def make_label(filename, *, bg, ink, accent, brand, classtype, abv_line,
               net, extra_lines, warning_prefix, include_warning=True):
    W, H = 1000, 1400
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)

    # border frame
    d.rectangle([30, 30, W - 30, H - 30], outline=accent, width=6)
    d.rectangle([46, 46, W - 46, H - 46], outline=accent, width=2)

    y = 120
    y = _center(d, y, "• EST. PROTOTYPE SERIES •", ImageFont.truetype(F_SANS, 26), W, accent)
    y += 30
    for line in brand.split("\n"):
        y = _center(d, y, line, ImageFont.truetype(F_BOLD, 78), W, ink)
    y += 10
    d.line([200, y, W - 200, y], fill=accent, width=3)
    y += 40
    for line in classtype.split("\n"):
        y = _center(d, y, line, ImageFont.truetype(F_SERIF, 44), W, ink)
    y += 30
    y = _center(d, y, abv_line, ImageFont.truetype(F_SANS_B, 40), W, ink)
    y = _center(d, y, net, ImageFont.truetype(F_SANS_B, 40), W, ink)
    y += 20
    for line in extra_lines:
        y = _center(d, y, line, ImageFont.truetype(F_SANS, 28), W, ink)

    if include_warning:
        wf_b = ImageFont.truetype(F_SANS_B, 26)
        wf = ImageFont.truetype(F_SANS, 26)
        box_w = W - 160
        lines = _wrap(d, warning_prefix + " " + WARNING_BODY, wf, box_w)
        wy = H - 90 - len(lines) * 34
        d.rectangle([70, wy - 20, W - 70, H - 70], outline=ink, width=2)
        for i, line in enumerate(lines):
            font = wf_b if i == 0 else wf
            d.text((90, wy), line, font=font, fill=ink)
            wy += 34

    path = os.path.join(OUT, filename)
    img.save(path)
    print("wrote", path)


# 1) Compliant bourbon — matches the README's example application exactly.
make_label(
    "old_tom_bourbon.png",
    bg=(244, 236, 216), ink=(40, 26, 12), accent=(122, 62, 18),
    brand="OLD TOM\nDISTILLERY",
    classtype="Kentucky Straight\nBourbon Whiskey",
    abv_line="45% Alc./Vol. (90 Proof)",
    net="750 mL",
    extra_lines=["Distilled and Bottled by Old Tom Distillery,",
                 "Bardstown, Kentucky"],
    warning_prefix=WARNING_PREFIX,
)

# 2) Gin with two violations: label says 47% (application will say 44%)
#    and the warning prefix is title-case — Jenny's real-world catch.
make_label(
    "coastal_pine_gin.png",
    bg=(228, 240, 238), ink=(16, 60, 56), accent=(20, 110, 100),
    brand="COASTAL PINE",
    classtype="Distilled Gin",
    abv_line="47% Alc./Vol. (94 Proof)",
    net="750 mL",
    extra_lines=["Produced and Bottled by Coastal Pine Spirits Co.,",
                 "Astoria, Oregon"],
    warning_prefix="Government Warning:",
)

# 3) Wine missing the government warning entirely.
make_label(
    "silver_creek_wine.png",
    bg=(245, 240, 245), ink=(60, 20, 50), accent=(120, 40, 100),
    brand="SILVER CREEK\nVINEYARDS",
    classtype="Willamette Valley\nPinot Noir",
    abv_line="13.5% Alc. by Vol.",
    net="750 mL",
    extra_lines=["Vinted and Bottled by Silver Creek Vineyards,",
                 "Dundee, Oregon", "Contains Sulfites"],
    warning_prefix=WARNING_PREFIX,
    include_warning=False,
)
