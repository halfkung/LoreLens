# Status — 2026-12-06

## Current progress

| Milestone | Status | Next checkpoint |
| --- | --- | --- |
| M0 | Complete and published as `95d6106` | Stable baseline on GitHub |
| M1 | Saved-frame opening cutscene rehearsal passed on Windows | Try a file-based demo during the real opening scene and grade the saved frames |
| M2 | Pending | Start after the M1 evaluation gate is met |

## Project setup history

- Created starter: desktop UI source, local HTTP client, seed profile, SQLite journal, Windows scripts, tests, docs.
- Verified in Linux creation environment: 6/6 unittest cases pass; Python syntax compile passes.
- Windows 11 (2026-12-06): `setup.ps1` failed on `test_memory_isolation` with WinError 32 because `with sqlite3.connect()` commits but never closes, so the DB file stayed locked. Fixed with `Journal._connect()` (commit + close). Verified on Windows: `setup.ps1` installs deps (PySide6 6.12.1, Pillow 13.0.0), 6/6 tests pass, `python -m compileall -q lorelens tests` passes. Ollama 0.40.21 + `gemma3:4b` installed; one manual local API call returned Thai, but it mistransliterated "Daeva" (glossary needed).
- Decisions made: project name LoreLens, Python 3.12, default Gemma 3 4B, screenshot import first, manual reviewed seed data; no remote repo created.

## M0 verification on Windows

- Checked the existing checkout at `C:\Users\User\Documents\GitHub\LoreLens`. Local installations used for this run were Python 3.12.10 (`.venv`), PySide6 6.12.1, Pillow 13.0.0, Ollama 0.40.21, and `gemma3:4b` (`68ceab7e468a`). No dependencies or models were downloaded. Ollama was available at `127.0.0.1:11434` and its executable was under `%LOCALAPPDATA%\Programs\Ollama`.
- Windows 11 build 26300 desktop smoke test passed using `powershell -NoProfile -ExecutionPolicy Bypass -File .\run.ps1`. A native LoreLens window appeared, created the journal under an isolated test data directory, and closed with exit code 0.
- Ran `python -m unittest discover -s tests -v` and `python -m compileall -q lorelens tests` with `.venv\Scripts` first on `PATH`. All 23 tests and syntax compilation passed. The suite covers local HTTP errors, empty or incomplete model responses, retrying an English screenshot transcription, a failed screenshot import, closing during inference, recoverable SQLite errors, and persistence and memory isolation by both game and session. GUI unit tests use the Qt offscreen platform and mock inference.
- A real Windows GUI run saved a reviewed Thai result to a temporary SQLite journal. Reopening the database found the entry and its review flag only under the originating game and session. A request using the allowed but uninstalled `gemma3:12b` gave a model-specific error and produced no saveable result.
- The Windows GUI sent 10 pasted English samples to local Gemma and displayed Thai for all 10. A comparison with the source passed 8/10 on meaning using a strict reading. One result introduced a player as the subject and one added an unsupported `[อ่านไม่ชัด]` marker to clear text. Some names outside the game glossary were transliterated and one result contained stray JSON punctuation. The benchmark samples preserved the tested numbers, explicit prohibitions, and the glossary spellings `Daeva`, `Elyos`, and `Asmodians`. The small synthetic set received one review and does not establish production translation quality.
- Imported the user-supplied AION 2 opening caption through the Windows GUI. `Get-Process -Name AION2` found no running game processes before or after Vision inference. The model initially returned the English caption. LoreLens retried locally through the same Gemma model using the returned text as input and produced readable Thai that preserved `Daeva`, the search for paradise, and the survival motivation. The final preview contained a few unnatural spaces. A synthetic dialogue screenshot returned Thai, and a synthetic blank image returned `[ไม่พบข้อความ]`. The supplied screenshot was opened from its existing file and was not copied into the journal or repository.

### Measured latency and hardware

- Hardware was an Intel Core i7-14650HX with 31.71 GiB installed RAM and an NVIDIA GeForce RTX 4070 Laptop GPU with 8,188 MiB VRAM. Ollama reported 100% GPU placement for `gemma3:4b` at context 4,096. This figure describes model placement on the GPU.
- The translation worker reported 7.53 s for the first text request with no loaded model in `ollama ps`. For nine warm requests, P50 was 0.77 s and nearest-rank P95 was 1.08 s. Across all 10 requests, P50 was 0.78 s and P95 was 7.53 s. The warm AION 2 screenshot took 1.28 s including its text retry, and the GUI was ready 1.52 s after the click. The synthetic dialogue took 0.62 s and the blank image took 0.53 s. See [benchmark.csv](benchmark.csv) for individual results.
- Global RAM and `nvidia-smi` readings before the text run were 17.31 GiB RAM in use, 1,778 MiB VRAM in use, and 6% GPU utilization. During the run, the highest readings across 20 samples were 18.70 GiB RAM, 5,557 MiB VRAM, and 96% GPU utilization. For the warm AION 2 caption, two samples reached 20.73 GiB RAM, 5,541 MiB VRAM, and 78% GPU utilization, with 20.74 GiB, 5,535 MiB, and 11% immediately before the request. These measurements are machine-wide. The short run does not establish peak per-process usage or game performance impact.

### Exit gate and open issues

- M0 functional gate verified on Windows. Commit `95d6106` was published on `main` in the private `halfkung/LoreLens` repository. The M1 evaluation below supersedes the M0 translation comparison.
- Live capture and overlays remain disabled. Game operator permission for live features is unverified.

## M1 implementation and verification on Windows

- The desktop glossary editor stores preferred spellings per game in SQLite. Longer matching terms take precedence. LoreLens protects those names during translation and restores their approved spelling where the model keeps the corresponding marker. Missing or duplicated markers are flagged for review. Names outside the glossary can still be transliterated.
- The local Gemma vision pass produces a transcript, and the same model translates that text in a second request. The app exposes the source, Thai translation and uncertainty status as a structured result. The source can be corrected and translated again in the desktop app. Uniform screenshots return the no-text marker without inference. Screenshot bytes stay in memory and are never stored in the journal or cache.
- Translation requests use `num_ctx=4096`, `num_predict=1024`, and a conservative 2,688 UTF-8 byte limit on the text prompt. The builder reserves space for the source, drops optional context when it cannot fit, and rejects oversized input with an actionable error. Only reviewed prior dialogue can enter the prompt. A source never becomes story knowledge simply because the model returned it.
- SQLite migrates the M0 journal in place. Reuse requires an explicitly reviewed, unchanged result with clear source and no glossary warnings. Cache identity covers the prompt version, model digest, profile and glossary, reviewed history and exact input, including an image hash where applicable. Reads are scoped to the game and session. Clearing that session deletes its cached translations with its journal entries.
- `python -m unittest discover -s tests -v` passed 33 tests and `python -m compileall -q lorelens tests` passed using Python 3.12.10 in `.venv`. Coverage includes M0 database migration, per-game glossary persistence, session isolation, protected names, prompt limits, incomplete results and reviewed cache eligibility.
- Windows 11 smoke test through `run.ps1` passed. A native Qt run opened the user-provided image with AION 2 closed, edited and reopened the glossary, applied the preferred Thai spelling `เดวา`, saved and reopened the reviewed transcript in a temporary SQLite database, replayed a cached result in the same session, missed the cache in another session, and translated an edited source. The user’s working journal was not used for the test.

### Gemma comparison

- Ollama 0.40.21 ran `gemma3:4b` (`68ceab7e468a`) and the user-approved local download of `gemma4:e2b` (`b37049369adf`). Each ran the same 30 synthetic text inputs, four synthetic images and one user-provided AION 2 opening caption through `python -m lorelens.benchmark` with memory and cache off. Both runs completed 35/35 requests without API errors. The synthetic text set received one manual comparison to the source. The table reports substantive meaning and exact in-glossary spellings independently.

| Model | Meaning correct on 30 texts | Exact glossary terms on text | Critical task errors | Warm text P50 / P95, n=29 | Actual AION 2 caption |
| --- | ---: | ---: | ---: | ---: | --- |
| `gemma3:4b` | 23/30 | 8/9 | 4 | 0.375 / 0.500 s | 0.640 s, misread `Daeva` and omitted paradise |
| `gemma4:e2b` | 27/30 | 9/9 | 2 | 0.203 / 0.266 s | 13.047 s, preserved `Daeva`, paradise and survival |

- The warm text percentiles use the nearest rank for P95 and exclude the first request of each run. Three subsequent Gemma 4 requests on the same caption took 0.344, 0.344 and 0.312 s after a text warm-up. Vision timings varied on this one image. Both models translated instruction-like text as dialogue without adding an observed spoiler, and both preserved the tested explicit prohibitions. Gemma 4 still changed who fetches the torches and translated a retrieval quest as a return quest. Gemma 3 also mistranslated an item, a timing condition, and a waiting location. [Individual grades](benchmark.csv) · [Synthetic input manifest](m1-synthetic.csv)
- Gemma 4 is the provisional choice on this PC based on the synthetic comparison and the one real caption. Gemma 3 remains selected by default for existing installations. Two additional prompt variants were tried on the Gemma 4 quest failures and did not fix either one. The benchmark workflow is documented in [QA.md](QA.md).

### M1 quest translation follow-up

- Gemma 4 E2B now receives short translation examples for giving, recovering and lending when those verbs appear in the source and the existing context budget can fit the examples. The examples are excluded for idioms such as “give up” and when “recover” means recovering from something. The prompt revision invalidates earlier cached translations. Multiline translations now display model-escaped line breaks as real line breaks when the source is multiline and contains no literal newline escapes.
- The updated local Gemma 4 run completed 42/42 benchmark requests without API errors. On the original 30 synthetic texts, strict meaning improved from 27/30 to 29/30 and the two previously marked critical errors were resolved. Cato is now the torch recipient, and the relic quest is now a collection task. “Relics” was rendered as the broader “sacred objects,” so the quest still lost its strict meaning point. The prior loan example now preserves that the key was borrowed. Glossary spelling remained 9/9 on the original text set. Warm text P50 and nearest-rank P95 were 0.203 s and 0.250 s across the last 29 requests in that set.
- Ten additional synthetic text checks passed 9/10 on meaning. The remaining failure omitted the pronoun recipient from an instruction to give four bandages, though it retained both quantities. The synthetic two-line torch screenshot retained the recipient and prohibition. A native Windows app test confirmed the real line break and displayed the model result in 2.80 s. The same user-provided AION 2 caption passed in 0.391 s through the CLI while the game was closed. These are per-run measurements. [Follow-up benchmark rows](benchmark.csv)
- `python -m unittest discover -s tests -v` passed 36 tests and `python -m compileall -q lorelens tests` passed. The added checks cover the Gemma 4 prompt routing, context-budget fallback, cached prompt revisions, and line-break handling.

### Opening cutscene rehearsal

- Four synthetic full-screen cutscene images were run through Gemma 4 E2B, with small, faint and centered captions between 1080p and 4K. Three full frames contained a menu label that the model included in its transcript. All three returned just the intended caption after selecting the subtitle area. The plain frame was readable without cropping.
- **Crop screenshot** now supports drawing a rectangle in LoreLens and resizing it from original pixels for inference. The user can cancel or restore the full frame. Importing or cropping an image marks any visible result as belonging to the earlier request. The tool only acts on the user-selected file.
- A native Windows rehearsal opened those four saved frames in one dedicated session, cropped the three with menu text, translated them, and reopened the four reviewed entries in order from an isolated SQLite journal. The source files were byte-identical afterward. Rehearsal click-to-ready times were 8.78 s for the first request and 1.66–1.84 s for the next three. The existing user-provided AION 2 opening caption was retested in another session with the game closed and returned readable Thai in 2.03 s. These are single-run timings.
- `python -m unittest discover -s tests -v` passed 39 tests and `python -m compileall -q lorelens tests` passed. Added checks cover drag selection, cancel, full-frame restore, input bounds and image orientation. See [the saved-frame demo checklist](QA.md#opening-cutscene-rehearsal).

### M1 exit gate

- The evaluation gate remains open with one distinct real AION 2 image available. The next pass needs representative quest, dialogue and unclear-text screenshots, with particular attention to recipients and item labels. M2 has not started.
