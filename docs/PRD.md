# PRD v0.1 — LoreLens
## Goal
Help the player understand dialogue and quests in Thai while playing games on Windows. AION 2 is the first game to verify. Once each game operator permits the workflow, the player should be able to read a short Thai caption without leaving the game window or setting up every scene. Use local Ollama and Gemma. Preserve readable narrative, quest instructions, proper nouns and emotional tone. No accounts or billing.
## Requirements
| ID | Priority | Requirement | Acceptance |
|---|---|---|---|
| LL-01 | P0 | Local vision + pasted text | User-selected screenshot or text translated by locally installed vision model; no cloud API or separate OCR. |
| LL-02 | P1 | Short scene context | Saved session memory was removed at the user's direction. The last 3 successful lines are kept in memory only and sent as context to resolve speakers and pronouns. Cleared by a new-scene button, game switch or app close. Nothing is written to disk. |
| LL-03 | P0 | AION 2 seed profile | Intro facts, glossary, source URLs, no future plot. |
| LL-04 | P0 | Error handling | Empty/invalid input, missing model, timeout, no visible dialogue; no fabricated success. |
| LL-05 | P0 | Performance | Report cold/warm latency; record RAM/VRAM before and during test; no game performance claims until measured. |
| LL-06 | P1 | Knowledge onboarding | Pick game, tick recommended or user-added public sources, read and summarize them locally into draft world-lore notes with sources; suggest glossary terms found verbatim in the notes; user approves; no paid search. |
| LL-07 | P1 | Retrieval and glossary | Retrieve bounded relevant approved context; user corrections preserved; context version tracked. |
| LL-08 | Removed 2026-12-06 | Story journal | Removed at the user's direction together with LL-02. Existing local rows are left in the SQLite file but are not read. |
| LL-09 | P0 | Read translated captions while playing | User picks the on-screen subtitle area per game. A configurable system hotkey translates once; automatic mode translates when the subtitle changes, waits for typing text, hides the caption when the subtitle disappears and never shows a repeated line twice. The Thai caption is a click-through, non-focusable window above the subtitle, excluded from capture. Starts only after a per-game in-app confirmation showing the game's policy links and risk (user decision 2026-12-07). No game process interaction or input simulation; frames stay in memory. |
| LL-10 | P2 | Packaging | Per-user Windows x64 installer that runs without Python, source ZIP with dependency lockfile, model diagnostics. User data survives upgrade and uninstall. |
| LL-11 | P0 | Rehearse captions in the standalone app | Play a timed sequence of selected saved images with Thai shown inside LoreLens. Measure readable time, missing/late captions and stale results. This workflow uses no live capture, global shortcut or overlay. |
| LL-13 | P0 | Remember the subtitle region | The user selects the subtitle area once per game. Later saved screenshots and rehearsal frames of that game are cropped to it before inference, and the Thai caption appears above the original subtitle in rehearsal. |
| LL-14 | P1 | Skip repeated subtitles | When the next frame shows the same subtitle as the last translated one, reuse that result without calling the model. A changed line must never show old Thai. |
| LL-12 | P1 | Find locally installed games | List titles from supported launcher metadata after the user opens the game picker. Start with Steam and Epic on Windows, keep manual entry available, and store only the selected game profile. |
## Out of scope
Commercial product, accounts, subscription, game mods, bots, automatic gameplay, game file extraction, paid APIs, automatic full-web scraping.
## Success criteria (targets, not measured)
30+ manually labelled samples: dialogue, quests, context ambiguity, names, negative instructions, blank images. >=90% acceptable semantic accuracy, no critical instruction reversals, >=95% glossary consistency, zero observed spoilers on test fixtures. Aim warm P95 <=3 seconds per cropped dialogue if hardware permits; if not prioritize quality/manual mode. Measure actual FPS impact only once live permission is confirmed; target <=10% reduction, report measured baseline and variance.
