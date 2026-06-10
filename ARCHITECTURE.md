# TTB LabelCheck — High-Level Architecture

## 1. Purpose

A prototype that verifies alcohol beverage label images against COLA application data, delivered as an **MCP (Model Context Protocol) server**. Any MCP-capable client (Claude Desktop, an agent runtime, or a thin internal UI acting as an MCP host) connects to the server and gains four verification tools. The LLM host supplies conversation, judgment framing, and natural-language summaries; the server supplies fast, deterministic, auditable compliance checks.

## 2. Why an MCP server

| Stakeholder constraint | Architectural response |
|---|---|
| "Results back in ~5 seconds or nobody uses it" (Sarah) | All inference is local OCR + string algorithms — measured **0.5–1.0 s per label**, no network round-trips. |
| "Our network blocks outbound traffic" (Marcus) | Zero external API calls. Tesseract OCR and RapidFuzz run in-process. The MCP transport is local stdio. |
| "Something my mother could figure out" (Sarah) | The agent-facing surface is conversational ("verify this label"); the MCP host renders results. No new UI to learn for a pilot. |
| "Handle batch uploads — 200–300 at once" (Janet via Sarah) | `verify_batch` tool: one call, parallelizable, returns a triage summary sorted worst-first. |
| "There's nuance… you need judgment" (Dave) | Tri-state results: **PASS / REVIEW / FAIL**. `STONE'S THROW` vs `Stone's Throw` scores in the REVIEW band and is routed to a human, never auto-failed. |
| "The warning has to be exact… all caps" (Jenny) | Dedicated warning check: verbatim body match with a high fuzzy bar (OCR-noise tolerant) plus a **literal** all-caps `GOVERNMENT WARNING:` prefix test. Title-case prefix ⇒ FAIL. |
| Standalone proof-of-concept, no COLA integration (Marcus) | Self-contained process; inputs are image paths + field values, outputs are JSON reports. Future COLA integration is a thin adapter in front of the same tools. |

## 3. System overview

```
┌─────────────────────────────┐         ┌───────────────────────────────────────┐
│  MCP Host / Client          │  stdio  │  ttb-labelcheck  (MCP server, Python) │
│  (Claude Desktop, agent     │◄───────►│                                       │
│   runtime, or internal UI)  │  JSON-  │  Tools                                │
│                             │  RPC    │   • extract_label_text                │
│  - agent conversation       │         │   • verify_label                      │
│  - renders reports          │         │   • verify_batch                      │
│  - human-in-the-loop on     │         │   • get_required_warning              │
│    REVIEW items             │         │  Resource                             │
└─────────────────────────────┘         │   • labelcheck://samples              │
                                        └──────────────┬────────────────────────┘
                                                       │ in-process calls
                                        ┌──────────────▼────────────────────────┐
                                        │  Verification Engine (labelcheck/     │
                                        │  engine.py — pure functions)          │
                                        │                                       │
                                        │  Image preprocess ─► Tesseract OCR    │
                                        │        │                              │
                                        │        ▼                              │
                                        │  Field checkers:                      │
                                        │   brand / class-type  (fuzzy partial) │
                                        │   ABV                 (regex+numeric) │
                                        │   net contents        (unit-normal.)  │
                                        │   origin / bottler    (fuzzy partial) │
                                        │   gov. warning        (verbatim+caps) │
                                        │        │                              │
                                        │        ▼                              │
                                        │  VerificationReport (JSON)            │
                                        │  overall ∈ {PASS, REVIEW, FAIL}       │
                                        └───────────────────────────────────────┘
```

## 4. Verification pipeline

1. **Preprocess** — EXIF rotation fix, grayscale, autocontrast, upscale-if-small, sharpen. Cheap, handles Jenny's "imperfect photo" cases partially without blowing the latency budget.
2. **OCR** — Tesseract (`--psm 4`, column-aware). Raw text retained in the report excerpt for auditability.
3. **Field checks** — each check is an independent pure function returning `{field, status, expected, found, score, note}`:
   - *Text fields* (brand, class/type, origin, bottler): normalized fuzzy partial-ratio. ≥97 → PASS, 80–96 → REVIEW, <80 → FAIL.
   - *ABV*: regex extraction of any `NN%`-near-`Alc/Vol` pattern, numeric equality (regulated value, zero tolerance).
   - *Net contents*: quantity+unit parsed and normalized to mL (mL/cL/L/fl oz), compared numerically.
   - *Government warning*: (a) prefix must exist, (b) prefix must be literally `GOVERNMENT WARNING:` in caps, (c) body must match the 27 CFR Part 16 wording at ≥97 fuzzy (absorbs OCR noise, rejects rewording).
4. **Aggregate** — overall status is the worst per-field status. Batch results sort FAIL → REVIEW → PASS so agents triage immediately.

## 5. Tool contracts (summary)

| Tool | Input | Output |
|---|---|---|
| `extract_label_text` | `image_path` | raw OCR text |
| `verify_label` | `image_path`, `brand_name`, optional `class_type`, `alcohol_content`, `net_contents`, `origin`, `bottler` | full per-field report + overall + `elapsed_ms` |
| `verify_batch` | list of the above objects | `{summary: counts, total, reports[] worst-first}`; per-item errors are isolated and never abort the batch |
| `get_required_warning` | — | verbatim mandated warning statement |

## 6. Key design decisions & trade-offs

- **Deterministic core, LLM at the edge.** Compliance verdicts must be reproducible and explainable to auditors; the LLM never decides PASS/FAIL — it orchestrates tools and explains results. This also keeps the 5-second budget safe.
- **Tri-state over binary.** Encodes the agent-judgment requirement directly in the data model instead of forcing false precision.
- **stdio transport.** Simplest, firewall-proof, and the standard for desktop MCP hosts. Swapping to SSE/HTTP for a shared deployment is a one-line `mcp.run()` change.
- **Stateless server.** No images or PII persisted (Marcus's retention concern). Reports exist only in the transcript.
- **Known limitations (prototype scope):** stylized/curved typography degrades OCR accuracy; severe perspective/glare cases still need rejection-and-resubmit; bottler/origin checks are presence checks, not address validation; beverage-type-specific rule variations (wine ABV exemptions, malt beverage rules) are not yet modeled — the checker registry is designed so each is one added function.

## 7. Path to production (informational)

Containerize the server; front it with SSE behind the agency proxy; add a queue worker pool for batch season; add per-beverage-type rule profiles; persist reports to an audit store with retention policy; FedRAMP-relevant boundary stays small because the entire ML surface is one local OCR binary.
