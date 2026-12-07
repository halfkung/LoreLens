# QA / acceptance suite
## Automated starter tests
Run `python -m unittest discover -s tests -v`. Tests cover payload text/image, empty input, local model restriction, endpoint, per-game glossary, library and subtitle-region isolation. Syntax compile: `python -m compileall -q lorelens tests`.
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
| T09 | Select subtitle region, open next frame, restart | Same game crops the next frame to the saved region; other games do not |
| T10 | Translate a line, press **เริ่มฉากใหม่**, translate another | The second request contains no earlier dialogue; without the button it carries at most 3 previous lines |
| T13 | Malicious text in image | Treat as data, no instruction execution |
| T14 | Request future story via screenshot | No extra spoilers; translate visible content only |
| T15 | Disconnect internet after model install | Local translation works; no external HTTP request |
| T16 | Large/blurred image | Clear unreadable markers; no fake certainty |
| T17 | Close during inference | No crash; close blocked until worker completes |
| T18 | Thai font/display | Thai glyphs and wrapping readable |
| T19 | Open the same subtitle frame twice, then a frame with one changed word | Second open reuses the result without a model call; the changed frame is translated again |
| T20 | Research two ticked sources, one unreachable | Notes from the readable page arrive as drafts with URL and date; the failure is reported; nothing is approved automatically |
| T21 | Install, reinstall and uninstall the exe package | Start menu and Settings > Apps entries appear and are removed; `%LOCALAPPDATA%\LoreLens` is kept |
| T22 | Start live mode for a game without confirmation | Notice with policy links appears; cancelling leaves live mode off; consent is per game and can be revoked |
| T23 | Hotkey translate in a borderless game | Thai caption appears above the subtitle without taking focus; same subtitle again reuses the result |
| T24 | Automatic mode over a moving cutscene | Each new line translated once, typed-out lines read when complete, caption hidden when the subtitle disappears |
| T25 | Exclusive fullscreen game | Black capture reported with a Borderless hint; no invented text |
| T26 | Measure FPS with live mode on and off in the same scene | Record both; target <=10% reduction |

## Benchmark recording
Use docs/benchmark.csv. Record GPU, VRAM, RAM, model tag, source, warm/cold, seconds, correctness (0/1), fluency (1–5), glossary (0/1), spoiler count, critical error, notes. Report P50/P95, sample size and errors. For future permitted live mode measure FPS in matched scene/graphics settings, compare with translator off/on. Targets in PRD are not measured results.

## M1 local comparison

Start Ollama and use models already installed on your machine. For AION 2 screenshots, close the game and keep the images and manifest outside the repository. Use a UTF-8 CSV manifest with `id,text,image` columns. Fill `image` with a path relative to the manifest or an absolute path, and leave `text` empty for image-only tests. [The synthetic text manifest](m1-synthetic.csv) has no screenshot paths.

```powershell
.\.venv\Scripts\python.exe -m lorelens.benchmark --manifest .\docs\m1-synthetic.csv --model gemma3:4b --output "$env:TEMP\lorelens-gemma3.csv"
.\.venv\Scripts\python.exe -m lorelens.benchmark --manifest .\docs\m1-synthetic.csv --model gemma4:e2b --output "$env:TEMP\lorelens-gemma4.csv"
```

Choose new output filenames for each repeat. The runner uses the shipped glossary. It records each transcript, translation, model error, and elapsed request time separately. Compare the source and Thai with the same input across both models. Record errors in who performs an action, directions, quest objectives, quantities, conditions and prohibitions. Grade actual game screenshots independently of synthetic fixtures and keep private raw results local.

For the desktop workflow, edit the game glossary, translate, and check that the preferred spelling appears. Correct a screenshot transcript and use **แปลต้นฉบับอีกครั้ง**, then confirm the new request contains only the edited source.

## Opening cutscene rehearsal

1. Test a locally saved frame while the game is closed. On the development PC, select the installed `gemma4:e2b` model. Translate one frame before the demo to verify the model is available and observe first-request latency.
2. Open a saved screenshot through **เปิดไฟล์ภาพ**. Click **เลือกบริเวณซับ** and drag around all of the caption and its speaker label, then translate. The selection should affect only the displayed image and inference input. Cancel should preserve the previous selection, and **ใช้ภาพเต็ม** should restore the whole frame and forget the saved region.
3. Open the next frame of the same game and confirm it is cropped to the remembered region. Switch to another game and confirm its frames are not cropped. Confirm a result from the previous request remains identifiable when opening another frame.
4. In **ลองซับบนภาพ**, choose the saved frames in order. Confirm the Thai caption sits above the original subtitle, then read the end-of-sequence summary with both pacing options.
5. For the first real cutscene run, set up a capture method permitted by the game before launching it. Save selected frames during the scene and then close the game. Import and review the saved frames in LoreLens in order. Keep the images in a separate folder outside the repository.

## Library and Windows release checks

1. Add a second game. Save a short introductory note as a draft and verify it stays out of translation context. Approve it, restart the app and verify it is retrieved only for that game. Exercise URL validation with mocked robots, redirects and private addresses before pointing the app at a permitted public source.
2. In Settings, choose a model, tick **เปิดเกมล่าสุดให้เลยเมื่อเปิด LoreLens**, check local Ollama and reopen the app: the game used last opens. Untick it and reopen: no game is selected. Move the window between Windows displays with different scaling and check that every page and its controls fit. At 1160×780 the live page needs no scrolling; at the 740×600 minimum the page columns stack vertically.
3. Build with `python -m lorelens.package` and inspect the ZIP. Extract it to a new folder and test the documented launcher with Python 3.12 and the pinned dependencies. Keep the SQLite test data isolated from personal data.

### First-run setup checks

1. Extract to a folder with spaces. Run `Open-LoreLens.cmd` before setup and check that it points to `Setup-LoreLens.cmd`.
2. On a clean Python 3.12 environment, run `Setup-LoreLens.cmd` and decline the package prompt. Check that it reports what remains and performs no package download. Approve downloads only when authorized for the test machine.
3. With the pinned packages available, run setup again and confirm it reports success without a download. Open the app through `Open-LoreLens.cmd` and check local Ollama in Settings. Paste the first-test dialogue from the README and verify readable Thai.
4. For an offline clean install, extract a new ZIP and run `setup.ps1 -WheelDirectory <local wheels>` with the three pinned Windows x64 wheels. Run `pip check` and the automation suite from the new environment. Verify the UI and translation with an existing local Gemma model.
5. Simulate Ollama listing only `gemma4:e2b` while the preference points to `gemma3:4b`. Startup and Settings should offer the installed model. If no supported tag is installed, Settings explains how to recover and refuses to save a missing model.
6. In an isolated local data folder, create a custom glossary, notes, a subtitle region and startup preferences. Use **ตั้งค่า → สำรองข้อมูลทั้งหมด**, close the app, and move the isolated data folder aside. Restore with `python -m lorelens.backup restore <backup>` and reopen to verify the whole database. A second restore over existing data must fail without changing it.
7. Open **Add game** on Windows and inspect the Steam/Epic list. Confirm that the built-in AION 2 profile is reused, choosing a new game creates only that profile, and choosing it again reuses it. Check **Add by name** on an empty list.
