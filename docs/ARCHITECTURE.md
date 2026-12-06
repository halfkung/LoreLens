# Architecture
PySide6 sends work to a background thread. Ollama at `127.0.0.1:11434` transcribes screenshots and then translates the recognized or pasted text. The app exposes a structured result with editable source and Thai translation, an uncertainty status, and glossary warnings. For screenshots, the app can extract the selected rectangle from original-resolution pixels before limiting the frame to 1600px per dimension for inference. The original file is unchanged and the app retains no image bytes on disk. Translation quality requires review.

SQLite holds the per-game glossary and the game/session journal. The text prompt includes reviewed dialogue within a fixed context budget. Approved glossary terms are protected during translation and restored afterward. Only unchanged reviewed results without uncertainty or glossary warnings are reusable. The cache shares the journal scope and lifecycle, with keys based on the prompt and context versions, model digest and hashed input.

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
