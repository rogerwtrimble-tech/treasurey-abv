# ttb-labelcheck — MCP Label Verification Server

Verifies alcohol beverage label images against TTB COLA application fields.
Local-only pipeline (Tesseract OCR + fuzzy matching), tri-state results
(PASS / REVIEW / FAIL), sub-second per label.

## Layout

```
ARCHITECTURE.md          high-level architecture
labelcheck/engine.py     deterministic verification core
labelcheck/server.py     MCP server (4 tools, 1 resource)
generate_samples.py      regenerates the 3 sample labels
samples/                 3 sample label images
tests/test_engine.py     end-to-end engine tests
requirements.txt
```

## Setup

```bash
# system dependency
apt-get install -y tesseract-ocr        # or: brew install tesseract

pip install -r requirements.txt
python generate_samples.py              # (samples are pre-generated)
```

## Run the MCP server

```bash
python -m labelcheck.server             # stdio transport
```

Claude Desktop / MCP host config:

```json
{
  "mcpServers": {
    "ttb-labelcheck": {
      "command": "python",
      "args": ["-m", "labelcheck.server"],
      "cwd": "/path/to/ttb-label-mcp"
    }
  }
}
```

## Tools

| Tool | Purpose |
|---|---|
| `verify_label` | Verify one label image against application fields |
| `verify_batch` | Verify many labels; triage summary, worst-first |
| `extract_label_text` | OCR only |
| `get_required_warning` | Verbatim mandated warning statement |

## Sample labels (expected outcomes)

| Image | Scenario | Expected |
|---|---|---|
| `samples/old_tom_bourbon.png` | Matches the example application exactly | **PASS** |
| `samples/coastal_pine_gin.png` | Label 47% vs application 44%; warning prefix in title case | **FAIL** (2 violations) |
| `samples/silver_creek_wine.png` | Government warning missing entirely | **FAIL** |

## Test

```bash
python tests/test_engine.py
```

## Live web app (GitHub Pages)

A browser-only build of the same verification engine (Tesseract.js, no backend):
**https://rogerwtrimble-tech.github.io/treasurey-abv/**

Source: `docs/index.html`. All OCR runs client-side; no images leave the browser.
