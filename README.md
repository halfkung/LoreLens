# LoreLens — Local AI Game Translator & Story Companion
Personal Windows desktop project for AION 2. See [milestone status](docs/STATUS.md) for verification and open issues.

## What works
- Import a user-saved PNG/JPEG/WebP screenshot, crop it in LoreLens if needed, or paste text. Translation uses local Ollama with the Gemma vision model.
- AION 2 introductory profile and a per-game glossary editor. Reviewed session dialogue can be included within a bounded context.
- Editable source transcription and Thai translation. Reviewed results and the session cache are stored in the local SQLite journal.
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
2. For an opening cutscene, save the frames you want using a capture method the game permits. Import those files after closing the game. Use one session for the cutscene and open its images in the order they appeared.
3. Open a screenshot and select an installed model. To work with small subtitles or exclude menu text, click **Crop screenshot**, drag around the subtitles and use **Use crop**. **Use full image** restores the whole frame. Click **Translate locally** and check the source and Thai. Edit the source and use **Translate edited source** if needed. Tick the review box after checking both fields, then save.
4. Record latency shown in the app; see docs/QA.md. Journal path: `%LOCALAPPDATA%\LoreLens\journal.sqlite3`. Clear a session in the app or delete the DB while closed to reset all local history.

## Codex handoff
Open this folder in VS Code or Codex. Read AGENTS.md, docs/PRD.md, docs/ARCHITECTURE.md, docs/ROADMAP.md, docs/QA.md and docs/CODEX_START.md. Start from milestone M0, not all milestones at once. Git is optional; recommended local version control. No remote repo is required.

## Status / known limitations
See [verification results](docs/STATUS.md) and the [local benchmark workflow](docs/QA.md). Review the model's source transcription, warnings and Thai before saving. The journal stores selected results and the game profile contains only a small set of introductory facts.

## Game policy
Check https://www.plaync.com/policy/operation/aion2global/en and https://help.plaync.com/faq/aion2global/view?faqNo=7164. Unauthorized programs can lead to sanctions. There is no verified blanket permission for overlays/capture. Keep live modes disabled until the relevant regional operator confirms permitted use. Do not bypass protection. Personal use does not remove terms or copyright obligations. Store only needed source notes and user-provided materials; do not distribute game assets.
