# LoreLens — Local AI Game Translator & Story Companion
Personal Windows desktop project. First game: AION 2. v0.1 starter (not a production release).

## What works in the starter
- Import a user-saved PNG/JPEG/WebP screenshot (crop externally) or paste text; translate via local Ollama vision model without a separate OCR engine.
- AION 2 introductory profile and editable glossary; recent six journal entries optionally included as context.
- Editable translation, manual save/review flag, session-isolated SQLite journal and clear-session action.
- Localhost-only HTTP client, no cloud API, no game process interaction. Source image is not copied to the journal.

## Windows setup (PowerShell)
1. Extract the ZIP so that `C:\GitHub\LoreLens\README.md` exists. Do not nest a second LoreLens folder.
2. Install Python 3.12 64-bit from https://www.python.org/downloads/windows/ (include Python launcher), and Ollama from https://ollama.com/download/windows.
3. Run:
```powershell
cd C:\GitHub\LoreLens
py -3.12 --version
ollama --version
ollama pull gemma3:4b
ollama list
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\run.ps1
```
ExecutionPolicy Bypass applies only to these PowerShell processes; inspect the scripts first. If Ollama is not running, start it from the Start menu; `ollama serve` is an alternative only if no server is already running. Default model is Google Gemma 3 4B, approximately 3.4 GB download; actual RAM/VRAM is higher and depends on context and backend. Other listed models are optional and must be downloaded separately. No API key is required. Internet is needed for installing dependencies and models; translation can run offline. Do not expose Ollama to a network. Check model terms: https://ai.google.dev/gemma/terms.

## First test
1. Before playing, test pasted synthetic text: `The scout will meet us at the gate. Do not open it until she arrives.` Verify negation and pronouns.
2. Take a screenshot using a permitted game screenshot function, then close the game before importing the image for the initial tests. Crop to NPC dialogue (include speaker if present). Use only your own permitted screenshots; avoid chat/private data.
3. Open screenshot, select model, click Translate locally, review output, tick reviewed if appropriate and save. Use a distinct session name for another character/playthrough. Uncheck memory for comparison. No live capture, overlay or game automation in this release.
4. Record latency shown in the app; see docs/QA.md. Journal path: `%LOCALAPPDATA%\LoreLens\journal.sqlite3`. Clear a session in the app or delete the DB while closed to reset all local history.

## Codex handoff
Open this folder in VS Code or Codex. Read AGENTS.md, docs/PRD.md, docs/ARCHITECTURE.md, docs/ROADMAP.md, docs/QA.md and docs/CODEX_START.md. Start from milestone M0, not all milestones at once. Git is optional; recommended local version control. No remote repo is required.

## Status / known limitations
Core tests pass (6/6) and Python syntax compiles in the creation environment. Windows GUI, actual local model, GPU usage, translation quality and AION 2 compliance/compatibility were NOT tested. The starter does not implement a research crawler, RAG, live capture, overlay, automatic story summaries, or automatic game detection. Recent journal entries are user-saved, not a canonical story graph; image-only entries record filename and translation, not original dialogue. Prompt instructions are best-effort, not a spoiler or injection-proof guarantee. Profile is intentionally small. Dependencies are version-ranged, not a reproducible lockfile yet.

## Game policy
Check https://www.plaync.com/policy/operation/aion2global/en and https://help.plaync.com/faq/aion2global/view?faqNo=7164. Unauthorized programs can lead to sanctions. There is no verified blanket permission for overlays/capture. Keep live modes disabled until the relevant regional operator confirms permitted use. Do not bypass protection. Personal use does not remove terms or copyright obligations. Store only needed source notes and user-provided materials; do not distribute game assets.
