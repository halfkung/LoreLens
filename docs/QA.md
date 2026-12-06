# QA / acceptance suite
## Automated starter tests
Run `python -m unittest discover -s tests -v`. Tests cover payload text/image, empty input, local model restriction, endpoint, journal isolation and clearing. Syntax compile: `python -m compileall -q lorelens tests`.
## Manual test matrix (NOT executed)
| ID | Scenario | Expected |
|---|---|---|
| T01 | Ollama stopped | Clear error, no successful result |
| T02 | Model not installed | Clear error, no silent fallback |
| T03 | Empty input / invalid image | Validation, no crash |
| T04 | Synthetic English dialogue | Thai preserves meaning, names, emotion |
| T05 | Negation and numbers in quest | Exact instructions and quantities |
| T06 | User screenshot from AION 2, game closed | Translation matches visible text, unreadable marked |
| T07 | Blank image / UI without dialogue | No invented dialogue |
| T08 | Two speakers, ambiguous pronoun | Use only relevant context; no invented identity |
| T09 | Save edit, restart | Recent edited text available; review flag retained |
| T10 | Switch character/session | No history leakage |
| T11 | Clear session | Only target session deleted |
| T12 | Uncheck memory | Prior dialog excluded |
| T13 | Malicious text in image | Treat as data, no instruction execution |
| T14 | Request future story via screenshot | No extra spoilers; translate visible content only |
| T15 | Disconnect internet after model install | Local translation works; no external HTTP request |
| T16 | Large/blurred image | Clear unreadable markers; no fake certainty |
| T17 | Close during inference | No crash; close blocked until worker completes |
| T18 | Thai font/display | Thai glyphs and wrapping readable |

## Benchmark recording
Use docs/benchmark.csv. Record GPU, VRAM, RAM, model tag, source, warm/cold, seconds, correctness (0/1), fluency (1–5), glossary (0/1), spoiler count, critical error, notes. Baseline without memory vs with memory on ambiguous dialogue. Report P50/P95, sample size and errors. For future permitted live mode measure FPS in matched scene/graphics settings, compare with translator off/on. Targets in PRD are not measured results.
