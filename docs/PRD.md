# PRD v0.1 — LoreLens
## Goal
Help the player understand dialogue and quests in Thai while playing games on Windows. AION 2 is the first game to verify. Once each game operator permits the workflow, the player should be able to read a short Thai caption without leaving the game window or setting up every scene. Use local Ollama and Gemma. Preserve readable narrative, quest instructions, proper nouns and emotional tone. No accounts or billing.
## Requirements
| ID | Priority | Requirement | Acceptance |
|---|---|---|---|
| LL-01 | P0 | Local vision + pasted text | User-selected screenshot or text translated by locally installed vision model; no cloud API or separate OCR. |
| LL-02 | P0 | Session memory | Optional last six entries; isolate game + session; editable translations, review flag, deletion. |
| LL-03 | P0 | AION 2 seed profile | Intro facts, glossary, source URLs, no future plot. |
| LL-04 | P0 | Error handling | Empty/invalid input, missing model, timeout, no visible dialogue; no fabricated success. |
| LL-05 | P0 | Performance | Report cold/warm latency; record RAM/VRAM before and during test; no game performance claims until measured. |
| LL-06 | P1 | Knowledge onboarding | Pick game, enter official source URLs or import notes, extract facts into review queue with sources; user approves; no paid search. |
| LL-07 | P1 | Retrieval and glossary | Retrieve bounded relevant approved context; user corrections preserved; context version tracked. |
| LL-08 | P1 | Story journal | User-approved event summaries with evidence, chronological sessions, no assumed progression; export/delete. |
| LL-09 | P0, permission required | Read translated captions while playing | Start with one configurable capture shortcut and an external Thai caption after the user's decision and verified game operator permission. Provide a pause control and preserve game focus. Evaluate automatic caption changes only if that use is covered. |
| LL-10 | P2 | Packaging | Windows installer/portable build, dependency lockfile, model diagnostics. |
| LL-11 | P0 | Rehearse captions in the standalone app | Play a timed sequence of selected saved images with Thai shown inside LoreLens. Measure readable time, missing/late captions and stale results. This workflow uses no live capture, global shortcut or overlay. |
| LL-12 | P1 | Find locally installed games | List titles from supported launcher metadata after the user opens the game picker. Start with Steam and Epic on Windows, keep manual entry available, and store only the selected game profile. |
## Out of scope
Commercial product, accounts, subscription, game mods, bots, automatic gameplay, game file extraction, paid APIs, automatic full-web scraping.
## Success criteria (targets, not measured)
30+ manually labelled samples: dialogue, quests, context ambiguity, names, negative instructions, blank images. >=90% acceptable semantic accuracy, no critical instruction reversals, >=95% glossary consistency, zero observed spoilers on test fixtures. Aim warm P95 <=3 seconds per cropped dialogue if hardware permits; if not prioritize quality/manual mode. Measure actual FPS impact only once live permission is confirmed; target <=10% reduction, report measured baseline and variance.
