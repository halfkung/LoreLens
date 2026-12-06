# Architecture
PySide6 sends work to a background thread. Ollama at `127.0.0.1:11434` transcribes screenshots and then translates the recognized or pasted text. The app exposes a structured result with editable source and Thai translation, an uncertainty status, and glossary warnings. For screenshots, the app can extract the selected rectangle from original-resolution pixels before limiting the frame to 1600px per dimension for inference. The original file is unchanged and the app retains no image bytes on disk. Translation quality requires review.

SQLite holds the per-game glossary, game library, remembered subtitle region and startup preferences. Each request is independent: the prompt contains the current text, the profile's introductory facts and approved library notes within a fixed context budget. No dialogue history, story events or translation cache are kept. Approved glossary terms are protected during translation and restored afterward. 

`research.py` reads a user-selected public URL using validated, pinned addresses and per-target robots checks. `catalog.py` indexes short source notes with SQLite FTS5 and returns only manually approved notes for the selected game. The lexical index works best with names and search terms that have word boundaries. The translator keeps reference context within the existing prompt budget.

The subtitle region is stored per game as fractions of the image width and height. The translate page and the rehearsal window crop saved screenshots of that game to the region before inference, so the same setting works across resolutions with the same aspect ratio. Built-in demo frames are always sent whole.

The desktop has Translate and Library tabs with a game selector and startup preferences. Live capture and overlay remain gated. Settings checks installed local Ollama models. `lorelens.package` builds the Windows source archive using an allowlist and excludes local data and model files.

`discovery.py` reads Steam registration entries in the Windows uninstall registry and Epic game manifests in the launcher's ProgramData folder when the user opens **Add game**. It uses display names and launcher attributes. The picker stores only the chosen title as a LoreLens profile and reuses an existing matching profile. Discovery stays local and does not touch game files or processes. [Windows registration fields](https://learn.microsoft.com/windows/win32/msi/uninstall-registry-key) · [Epic manifest location](https://dev.epicgames.com/documentation/en-us/unreal-engine/academic-installation-of-unreal-engine)

Research pipeline: user chooses game -> official intro source/allowed wiki -> fetch with timeouts, robots/terms checks, size limit, no private IP or redirects to private hosts -> plain text -> local extraction -> source-linked review -> approved KB. For unsupported sites use manual notes. No auto-execution of content. Store brief notes rather than copying entire pages. Web research needs internet; inference and reading stored knowledge do not.

Spoiler policy: intro lore allowlist; no later quest pages by default. If user supplies quest/progress, retrieve only observed/approved facts. Mark unknown if unclear. Model pretraining can still leak spoilers, so test and never promise perfect protection.

References: https://docs.ollama.com/capabilities/vision ; https://ollama.com/library/gemma3:4b ; https://aion2.plaync.com/en-us/about/index ; https://www.plaync.com/policy/operation/aion2global/en .
