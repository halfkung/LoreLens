# Architecture
Current: PySide6 UI -> worker thread -> prompt builder -> Ollama REST at 127.0.0.1:11434 -> editable Thai result -> optional SQLite journal. Image is resized to at most 1600px per dimension and sent as base64; no screenshot retention. The model is instructed to mark unclear text; output is not validated for Thai or factual accuracy yet. Only local model tags are allowed by the app. User must ensure model installed locally; no cloud model aliases.

Next:
- `capture/`: file/manual input adapter first; live capture explicitly gated, no game integration.
- `knowledge/`: game profile schema, source records, fetch/import, text extraction, review queue; safe introductory source classification.
- `retrieval/`: SQLite FTS5 first, optional multilingual local embeddings after benchmark. Select relevant approved facts only; strict token budget.
- `memory/`: source dialog, user-approved translation, observed story facts, summaries linked to evidence. Persist game/session/quest/user-confirmed chronology. Separate reference facts from observed facts. Never treat model inference as observed fact.
- `translation/`: normalized dialogue, context selection, prompt, structured outputs, cache keyed by image/text hash + profile/glossary/context/model versions. Do not cache failed or ambiguous results blindly.
- `ui/`: library, translator, glossary, journal and diagnostics. Show confidence/uncertainty as flags rather than uncalibrated percentages.

Research pipeline: user chooses game -> official intro source/allowed wiki -> fetch with timeouts, robots/terms checks, size limit, no private IP or redirects to private hosts -> plain text -> local extraction -> source-linked review -> approved KB. For unsupported sites use manual notes. No auto-execution of content. Store brief notes rather than copying entire pages. Web research needs internet; inference and reading stored knowledge do not.

Spoiler policy: intro lore allowlist; no later quest pages by default. If user supplies quest/progress, retrieve only observed/approved facts. Mark unknown if unclear. Model pretraining can still leak spoilers, so test and never promise perfect protection.

References: https://docs.ollama.com/capabilities/vision ; https://ollama.com/library/gemma3:4b ; https://aion2.plaync.com/en-us/about/index ; https://www.plaync.com/policy/operation/aion2global/en .
