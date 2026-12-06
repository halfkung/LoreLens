# Development roadmap (ordered)
| Milestone | Deliverables | Exit gate |
|---|---|---|
| M0 / v0.1 | Existing starter, Windows setup, model smoke test, error paths, UI review, benchmark 10 synthetic samples | Core tests + actual Windows screenshot/text translation; record model, hardware, results |
| M1 / v0.2 | AION 2 sample corpus (user screenshots), glossary editor, source transcription, context budget, compare Gemma models; optional cache | 30 samples graded; review critical mistakes; choose model based on measured latency/quality |
| M2 / v0.3 | Multi-game profiles, manual URL/note onboarding, approved source facts, FTS5 search, retrieval | Test isolation, blocked sources, prompt injection, spoiler fixtures, offline retrieval |
| M3 / v0.4 | Journal viewer, session history, verified events, summary with evidence, correction/export/delete | Resume story after restart; no cross-game leakage; no spoilers in test fixtures |
| M4 / v0.5 | Optional external overlay/capture only if authorized; otherwise improve standalone workflow; settings, packaging, diagnostics | Permission evidence or keep disabled; Windows DPI/multi-monitor tests, benchmark FPS if allowed |

Do not proceed past a failing gate. Model download size is not VRAM usage. If VRAM is limited, use smaller vision model or CPU/manual mode; do not silently switch to cloud. Suggested first model gemma3:4b, compare gemma4:e2b/e4b only after confirming local tags and runtime support.
