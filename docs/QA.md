# QA / acceptance suite
## Automated starter tests
Run `python -m unittest discover -s tests -v`. Tests cover payload text/image, empty input, local model restriction, endpoint, journal isolation and clearing. Syntax compile: `python -m compileall -q lorelens tests`.
## Manual test matrix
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

## M1 local comparison

Start Ollama and use models already installed on your machine. For AION 2 screenshots, close the game and keep the images and manifest outside the repository. Use a UTF-8 CSV manifest with `id,text,image` columns. Fill `image` with a path relative to the manifest or an absolute path, and leave `text` empty for image-only tests. [The synthetic text manifest](m1-synthetic.csv) has no screenshot paths.

```powershell
.\.venv\Scripts\python.exe -m lorelens.benchmark --manifest .\docs\m1-synthetic.csv --model gemma3:4b --output "$env:TEMP\lorelens-gemma3.csv"
.\.venv\Scripts\python.exe -m lorelens.benchmark --manifest .\docs\m1-synthetic.csv --model gemma4:e2b --output "$env:TEMP\lorelens-gemma4.csv"
```

Choose new output filenames for each repeat. The runner uses the shipped glossary with session memory and cache disabled. It records each transcript, translation, model error, and elapsed request time separately. Compare the source and Thai with the same input across both models. Record errors in who performs an action, directions, quest objectives, quantities, conditions and prohibitions. Grade actual game screenshots independently of synthetic fixtures and keep private raw results local.

For the desktop workflow, edit the game glossary, translate, and check that the preferred spelling appears. Correct a screenshot transcript with **Translate edited source** before saving. With session memory off, review and save an unchanged result, then repeat the exact request in the same session and check that the app reports a reviewed cache hit. Change the glossary, switch sessions, or clear the session and verify a new translation is required.

## Opening cutscene rehearsal

1. Test a locally saved frame while the game is closed. On the development PC, select the installed `gemma4:e2b` model. Translate one frame before the demo to verify the model is available and observe first-request latency.
2. For a full-screen image with small subtitles or menu text, open **Crop screenshot** and drag around all of the caption and its speaker label. Apply the crop, then translate. A crop should affect only the displayed selection and inference input. Cancel should preserve the previous selection, and **Use full image** should restore the whole frame.
3. Translate several frames in capture order in one new session. Confirm a result from the previous request remains identifiable when opening another frame. Review and save selected results, then confirm their order in the local journal.
4. For the first real cutscene run, set up a capture method permitted by the game before launching it. Save selected frames during the scene and then close the game. Import and review the saved frames in LoreLens in order. Keep the images in a separate folder outside the repository.
