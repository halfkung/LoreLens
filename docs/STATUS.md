# Status — 2026-12-07

## UX phase 3 · Keeping up with subtitles (in progress)

The user reported that Thai captions sometimes lagged behind the game. Measured with a stand-in game window (1459×300, borderless, scenery of blurred blocks moving every 100 ms behind a centred two-line subtitle, 30 AION-style lines with glossary names), real desktop capture through `LivePanel`, and local `gemma4:e2b` on the RTX 4070 Laptop GPU with no game running. Latency is from the line appearing to the Thai caption being shown; a stale caption is an old line's Thai shown while a newer line is on screen. Both builds were run from separate checkouts in the same session. Scripts and raw logs stayed in the session scratchpad.

| Build · line every | Lines shown | Median | P95 | Max | Stale |
| --- | --- | --- | --- | --- | --- |
| `228f674` · 3 s (1 run) | 29/30 | 1.51 s | 2.38 s | 2.49 s | 0 |
| `228f674` · 1.5 s (2 runs) | 24/30, 30/30 | 1.15 s, 1.08 s | 1.78 s, 1.28 s | 1.96 s, 1.41 s | 7, 0 |
| Working tree · 3 s (3 runs) | 30/30 each | 0.77–0.81 s | 1.00–1.02 s | 1.07–1.90 s | 0 |
| Working tree · 1.5 s (3 runs, one over dark scenery) | 30/30 each | 0.75–0.83 s | 0.85–0.97 s | 1.08–1.45 s | 0 |

The model itself took about 0.6 s for both calls when the GPU was free; the delay came from the live loop:

- **Scenery read as typing.** `caption_growing` counted gained text-like pixels, so bright scenery sliding behind the same line looked like text still typing out (up to 242 of 270 looks on one synthetic background) and held the translation for up to 4 s, missing whole lines. It now requires the text to reach further left, right, up or down by 8 px. Over 8 random backgrounds: 0 of 720 false detections, and two more letters were detected in 91 of 94 cases (the old rule: 57–80 of 94).
- **Results thrown away in flight.** Any small change while a request was running started a new generation and discarded the result for the line still on screen. Only a clearly different line (`CLEAR_CHANGE`, same line ≤0.49 and next line ≥1.27 of the mask on 30 lines) now discards it and takes the old Thai caption down at once; smaller changes queue one more read, and the same line read again is not shown twice.
- **Waiting.** Looks every 250 ms instead of 400 ms, a 100 ms second look before sending, a new line skips the back-off, and the back-off for repeated reads is capped at 2 s. Auto mode now also stops after repeated Ollama failures when lines change faster than requests fail.
- **Repeated lines.** A line read again over moving scenery reuses its translation without the text request (64 lines per game, memory only), and a line shown again after a flash is not added to the scene context twice.
- **Names.** All 24 misses in the first glossary check were the speaker Luteros, which the vision model read as “Lutheros” 20 times and the translation then turned into “ลูเธอร์อส”. A capitalised word one letter away from a name the glossary keeps unchanged now takes the glossary spelling; plurals, prefixes, lower-case words and words near two names are left alone. Glossary names in the Thai output: 88/112 before, 56/56 after. Prohibitions (“Do not …”) kept their meaning in 36/36 shown lines.
- Two translations in a row slower than 3 s show a hint on the live page to lower game graphics or cap FPS. README has a section on captions that cannot keep up.

Not measured yet: GPU contention with a real game (the likely cause of slow translations during play), text that types out or fades in under real capture, AION 2 itself, and Alt+Tab, pause, stop and closing the game after these changes (the existing automated tests for them pass).

**Second check with v0.9.5 and a 60 FPS cap: a regression, reverted.** GPU use fell to mostly 55–65% (100% in heavy moments) and power from about 77 W to 60 W. Repeat reads fell from 51% to 38% of image reads, but image reads took a median 1.1 s instead of 0.62 s, and model time per new line rose to 1.58 s. A controlled read of a test frame during play took 0.10–0.31 s of prompt time, so the model was not slower in general; the slow reads coincided with moments of 100% GPU. The user found v0.9.5 slower than before and sometimes had to translate a line by hotkey: the learned threshold skipped new lines whose change in the real game stayed below it. The threshold was removed (back to v0.9.4 reading); the dimmed previous line stays.

**Diagnostics for tuning against the real game.** Settings has **บันทึกตัวเลขวิเคราะห์แปลสด**, off by default. When on, live mode appends one JSON line per look and per result to `%LOCALAPPDATA%\LoreLens\live-diagnostics.jsonl`: capture time, total look time, change ratio, text-pixel count, the decision (same, changed, new-line, settling, typing, gap, queued, sent, blank) and the model time and outcome of each result. No images, subtitle text or translations are written (tested). This is what is needed to tell whether capture or inference causes stutter and why lines are read again.

Built `dist/LoreLens-Setup-0.9.6.exe` from this code. Quiet install, upgrade, launch (window open after 8 s) and quiet uninstall in a temporary folder passed; `install.json` reported 0.9.6 and data was kept. `python -m unittest discover -s tests -v` passed 168 tests and compileall passed.

**No translation after a graphics driver update.** After installing v0.9.6 and NVIDIA driver 621.47, the user reported that pressing the hotkey translated nothing. Ollama's log showed the model loading in 7.8 s, but the first `/api/chat` took 70.2 s: 73 prompt tokens took 37.7 s (1.9 tokens/s instead of about 1,400), with no error. CUDA was rebuilding its GPU code for the new driver; `%APPDATA%\NVIDIA\ComputeCache` gained files during that request. After it, 18 requests took 0.25–0.77 s. A later request with a 5-token prompt (cached prefix) took 12.6 s once, so each new kernel shape is rebuilt on first use. Once rebuilt: unload, cold load and a first vision request in 7.5 s + 1.7 s; 12 cutscene-style lines of different lengths in 0.27–0.99 s each, both calls included.

- `LocalClient.load(..., warm_up=True)` now also sends a 1600×260 picture (a wide subtitle area after `render_screenshot`) with an answer of at most 8 tokens, twice (the second reuses the cached prompt, the short-batch shape). The app's startup preload and the start of live mode use it; the 90 s keep-warm does not. Timeout 300 s.
- Checked against a cold GPU code cache: a second Ollama on port 11500 with `CUDA_CACHE_DISABLE=1` (the user's Ollama and cache untouched; renaming the cache folder was refused because it is in use). Three 2175×358 subtitle frames (the user's saved area size) after loading:

  | Warm-up | Load (+ warm-up) | First line | Next lines |
  | --- | --- | --- | --- |
  | none | 52.9 s | 46.3 s | 1.16 s, 0.55 s |
  | 64×32 picture | 111.7 s | 3.34 s | 1.18 s, 0.52 s |
  | 1600×260 picture | 111.8 s | 1.62 s | 1.12 s, 0.50 s |

  With the user's normal cache: load with warm-up 6.2 s, warm-up with the model already loaded 0.29 s, lines 0.51–1.18 s.
- While a request or the first warm-up has run for 8 s, live mode updates the live page and the quick bar every second with the seconds waited and that the first run after a driver update can take 1–2 minutes; when the warm-up ends it says the model is ready. A hotkey press while a line is being read now says it will be read next instead of doing nothing visible.
- Closing the app during a live-mode warm-up no longer asks the user to wait (it used to count as a running translation, which after a driver update could hold the window for minutes): the window closes and the warm-up is waited for out of sight, like the startup preload. The quick-bar notices for waiting last 2 s, so they do not outlast the wait.
- `python -m unittest discover -s tests -v`: 172 tests passed; compileall passed.

**Overall check before commit (no game running; the game was not captured).** Measured on this machine:

- VRAM by process (Windows GPU counters): the model's `llama-server` 3.0 GB, `dwm` 0.9 GB, Wallpaper Engine plus two Wallpaper Animator `mpv` 0.74 GB, Steam web helper 0.31 GB, Discord, VS Code, ChatGPT and NVIDIA Overlay about 0.5 GB together. On the 8 GB GPU that leaves about 2.5–3 GB for the game, which matches the 7.3–7.5 of 8.2 GB seen during play. Running out of VRAM makes games stutter.
- `num_ctx` 2048 instead of 4096 saves about 70 MB and switching it reloads the model (6 s): not worth it.
- CPU per auto-mode look on the GUI thread (`caption_mask` and comparisons, synthetic frames): 21 ms at 1400×150, about 61–65 ms at the user's 2175×358, 127 ms at 2560×500, four times a second plus settle looks. Almost all of it is the 5×5 Max/MinFilter. Computing it only around the bright pixels gave identical masks on 30/30 frames and took 2.6 ms over dark scenery and 47 ms over bright scenery. Not applied yet.
- Not measured: capture (`grabWindow`) cost during play, how often looks wait to settle in real cutscenes, and whether the overlay showing and hiding over a full-screen game causes hitches. The diagnostics log and an A/B play test answer these.

**Build v0.9.7** (warm-up, wait notices, the fixes below). Built `dist/LoreLens-Setup-0.9.7.exe` (85 MB). Quiet install into a temporary folder, upgrade over it, launch with temporary data (window `LoreLens` open after 8 s, journal created) and quiet uninstall (program, shortcut and registry entry removed, data kept) passed; `install.json` and the registry reported 0.9.7. `dist` holds only this installer and the ZIP.

**Fixes after the overall check (2026-12-08).** Measured with no game running; the game was not captured. Stand-in game runs: 1459×300 borderless window, 30 AION-style lines, bright blurred blocks moving every 100 ms, random scenery now seeded so settings can be compared on the same scenes, real desktop capture through `LivePanel`, real `gemma4:e2b`.

- **GPU clock capped (machine setting, not code).** During this check the RTX 4070 Laptop GPU stayed at 780–960 MHz in P3 at about 25 W while 95–99% busy, with SW power cap and SW thermal slowdown reported at 47 °C (max clock 3105 MHz, power limit 78 W). Ollama's own per-token times doubled against the logs of 2026-12-07 17:41–17:55 (prompt 0.30 → 0.63 ms/token, generation 6.2 → 13.6 ms/token, request median 0.18 → 0.45 s) with the same Ollama 0.40.21; the driver changed from CUDA 13.4 to 13.5 (621.47) in between. During play at 21:35 the GPU drew up to 77 W. The laptop was plugged in on the High performance plan; MSI Center services were running. The stand-in game timings below were taken under this cap. README now says how to check it.
- **Mask only around bright pixels.** `caption_mask` runs the 5×5 edge filters on the box around pixels of at least `TEXT_LEVEL` plus their 2 px reach. Identical to the whole-area mask on 14 test frames including text at the borders (test) and 30/30 random frames; at 2175×358 61 ms → 2.6 ms over dark scenery and 47 ms over bright.
- **Fewer repeat reads.** The back-off for a line confirmed again now caps at 4 s instead of 2 s; a clearly new line still skips it. 5 s lines over bright scenery, two seeds: image reads 118 → 94 and 108 → 91, median latency 1.01 → 1.13 s and 1.13 → 1.09 s (no consistent change), all 30 lines shown with no stale caption in all four runs.
- **Caption window stays up.** While live mode reads the game in front, the caption window stays shown (empty and see-through between lines) instead of being shown and hidden for every line, so Windows does not switch the game's presentation on every caption. Whether this removes any hitch in AION 2 is not measured. The hide hotkey, pause, stop and leaving the game still hide it (tested).
- **Standard subtitle area.** A game without a picked area now uses its profile's `live_region` (AION 2: 0.07, 0.72, 0.93, 0.97, from the area picked around its cutscene subtitles at 2560×1440) or the bottom-centre band, so **เตรียมแปลก่อนเล่น** starts in one press. It is not saved as a picked area, follows the monitor the game window is on (checked with windows on a 2560×1440 100% and a 1920×1080 125% monitor), and **ค่าเริ่มต้น** returns to it. A picked area stays where it was picked. A saved area on a missing monitor falls back to the standard one.
- **VRAM saving (setting, off by default).** `num_gpu` one short of the model's layers moves Ollama's picture reader to the CPU. RTX 4070 Laptop, gemma4:e2b (GPU capped as above): 3.0 GB → 1.83 GB, line median 0.59 → 1.46 s. Earlier in this check (probably also capped): full GPU 0.53 s; 35, 32, 28, 24, 16, 8 and 0 layers on the GPU took 1.83, 1.75, 1.65, 1.54, 1.27, 0.96 and 0.89 GB at 1.38–2.30 s. `num_ctx` 2048 saved only 70 MB. Every chat and generate request carries the same split, so the model is not reloaded between requests (one load observed per switch); turning it off unloads the model first, because Ollama otherwise keeps serving the copy loaded with the split.
- Not done: Windows Graphics Capture instead of `grabWindow` (capture cost during play is still unmeasured; the diagnostics log records it), and one model call from picture to Thai (would skip the glossary steps; quality not measured).
- `python -m unittest discover -s tests -v`: 177 tests passed; compileall passed.

**First check while playing (AION 2, installed v0.9.4).** The user reported that cutscene lines changed before the Thai could be read, and the game stuttered at maximum graphics. Monitored only from outside: Ollama's request log, `nvidia-smi` and LoreLens's CPU time; the game was not captured or inspected. From 21:35 to 21:42: 117 image reads and 57 translations, so 60 reads found a line already shown. Image read median 622 ms (max 1.44 s), translation median 418 ms (max 1.14 s), model time per new line median 1.07 s (max 2.58 s). The image was 224–231 tokens. GPU utilisation stayed at 90–100% and VRAM at 7.3–7.5 of 8.2 GB with the model fully on the GPU, before and after the user lowered the graphics. LoreLens used 2.3% of all CPU cores.

Changes from this:

- **Fewer repeat reads.** When the model confirms the same line, the change that caused the read is remembered for that line; a later change must exceed it by 25% to be read again (changes of 0.5 or more always are, and a new line, a blank or a different result starts over). This removes most of the repeat reads that loaded the GPU during cutscenes and that a new line had to wait behind. A test with the back-off disabled fails without this and passes with it.
- **The previous Thai line stays, dimmed.** A clearly new subtitle no longer hides the Thai caption at once: it turns grey until the new translation replaces it, or for at most 6 s, so the end of a line can still be read. A blank subtitle, no text, stop, pause and a new scene still hide it. The user chose this over two stacked lines.
- Not re-measured yet: the stand-in game run and a second play session with these changes. The stand-in game was not run because it opens a window over the user's game.
- Built `dist/LoreLens-Setup-0.9.5.exe` with these changes. Quiet install, upgrade, launch (window open after 8 s) and quiet uninstall in a temporary folder passed; `install.json` and the registry reported 0.9.5, data was kept. `python -m unittest discover -s tests -v` passed 167 tests and compileall passed.

**Deleting a game profile.** A profile added for a game that was later uninstalled stayed in **เลือกเกม…** with no way to remove it. The picker now marks such profiles “ไม่พบจาก Steam/Epic” and has **ลบโปรไฟล์…** for profiles the user added (not the built-in AION 2). After a confirmation that states the note count, `Journal.delete_game` removes, in one transaction, the game row, its notes and search index rows, glossary, sources, subtitle and live areas, live consent, caption position, linked program, manual flag and a startup choice pointing at it; other games' data is unchanged (tested with two other games including AION 2). The game's own files are never touched.

**Deleting the built-in AION 2 profile.** The user asked to remove an AION 2 profile as well. Its profile ships with the app, so **ลบโปรไฟล์…** now clears all of its data with the same `Journal.delete_game` and records `hidden_game:aion2`, which keeps it out of the game list and the picker after restarts. **เพิ่มด้วยชื่อ…** with “AION 2” lists it again with the shipped glossary. If a launcher scan reports AION 2 it is listed as detected regardless.

**Build v0.9.4** (adds clearing and hiding AION 2). Built `dist/LoreLens-Setup-0.9.4.exe` (85 MB). Quiet install into a temporary folder, upgrade over it, launch with temporary data (window open after 8 s) and quiet uninstall (program, shortcut and registry entry removed, data kept) all passed; `install.json` and the registry reported 0.9.4. Older build outputs in `dist` were removed at the user's request; only the latest installer and ZIP remain.

**Build v0.9.3** (adds profile deletion). Built `dist/LoreLens-Setup-0.9.3.exe` (85 MB). The same checks as 0.9.2 passed: quiet install into a temporary folder, upgrade over it, launch with temporary data (window open after 8 s), quiet uninstall removing program, shortcut and registry entry while keeping the data; `install.json` and the registry reported 0.9.3.

**Build v0.9.2.** Built `dist/LoreLens-Setup-0.9.2.exe` (85 MB) with `packaging/build_exe.py`. A quiet install into a temporary folder (own shortcut folder and registry name), an upgrade over it, a launch with temporary data (window `LoreLens` open after 8 s, journal created) and the quiet uninstaller all succeeded; `install.json` and the registry entry reported 0.9.2, and uninstall removed the program, shortcut and registry entry while keeping the data.

## UX phase 2 · First setup, glossary access and narrow windows (in progress)

Follow-up on the same day:

- **Reopening the last game is now a choice.** Settings replaces the startup-game list with **เปิดเกมล่าสุดให้เลยเมื่อเปิด LoreLens**, off by default. While it is off, the app starts with no game selected and choosing a game saves nothing. While it is on, the game used last is saved and reopens if it is still listed (detected by a launcher, built in, or chosen before as a profile). Unticking it forgets the game.
- **Keyboard.** Tab followed the page content before the sidebar menu on the live page. Tab now goes through the sidebar from top to bottom, then the page, on all three pages, and every Tab stop has a visible text or accessible name (page scroll areas, the URL field, the note filter and the notes table had none). Checked offscreen at 1160×780 and covered by a test.
- **Sample caption for a new user.** A test now starts with no saved game, picks AION 2, and reaches a Thai sample caption with one click on **ลองซับ**, using the four built-in sample frames, without opening the game or saved screenshots.
- `python -m unittest discover -s tests -v` passed 162 tests and `python -m compileall -q lorelens tests` passed. A real 150% Windows scaling setting is still untested.

Earlier on 2026-12-07:

Phase 2 was started in the working tree and left with 29 failing tests: `app.py` connected `LibraryPanel.glossary_requested`, which did not exist yet, and two tests still expected the removed research question after adding a game. Completed and checked:

- The library header has **คำศัพท์เกม**, which opens the same glossary dialog as the translator page. Adding a game no longer asks about research; the status points to the library, and a game with no sources or notes shows how to start **ค้นหาข้อมูลเกมให้** there. Nothing is read without that click.
- **Fixed a regression:** with startup selection limited to detected installations, AION 2 (not found by Steam/Epic) opened with no game selected, and `game_in_front` returned early, so the quick bar never appeared over the game. A game in front whose window the user linked now selects that game when nothing is selected, subject to the same busy/draft guards. Native check with Character Map as the linked program and a saved AION 2 preference: startup profile none, then with the stand-in in front the profile became AION 2 and the quick bar was visible.
- At 740×600 the library scrolled 56 px sideways (28 px page margins on a card needing 494 px). Narrow windows now use 14 px margins and move **เสนอคำศัพท์จากโน้ต** to a second line. Native measurement on a 100% and a 125% monitor, and with `QT_SCALE_FACTOR=1.5` on both: no page scrolls horizontally at 740×600 or 1160×780.
- When setup is complete and **ปรับซับและปุ่มลัด** is closed, the live page's latest-caption card uses the full width instead of leaving the empty left column.
- `python -m unittest discover -s tests -v` passed 152 tests. `python -m compileall -q lorelens tests` passed. Not done in phase 2: keyboard-only and Tab-order checks, a real 150% Windows scaling setting (only the Qt scale factor was used), and first-run onboarding with a sample caption for users without saved frames.

## UX phase 1 · Model status, game choices and result labels

- The local-model check, preload and inference connection errors feed the same status. Live capture stops when the app starts a new model check or confirms a dropped connection. Live start and standalone inference become available after the local model is confirmed again. Model-dependent library actions guide users to diagnostics when unavailable.
- The game picker labels discovered installations and saved profiles. At startup only a detected installation can reopen from the saved preference. Older and manually added profiles are still selectable. The library count uses the same rows as bulk actions, and the result pane retains its source filename after an image change.
- Native Windows smoke used an isolated database and a simulated missing installation and failed connection. The saved profile and note reopened from the picker. An actual Ollama check recovered the ready state. Local Vision with `gemma4:e2b` translated a synthetic “Do not open the gate.” frame to “อย่าเปิดประตู” in 9.58 s on that request. The output stayed attributed to the original file when opening the next image. This was a single desktop test, without a game or latency benchmark.
- `python -m unittest discover -s tests -v` passed 150 tests in 20.363 s. `python -m compileall -q lorelens tests` passed.

## UX UI review 2026-12-07

- Reviewed GitHub main at `cb70f59`. The Windows checkout also contained existing uncommitted changes to `lorelens/app.py` and `tests/test_app.py` that keep the bundled AION 2 profile available. The walkthrough and suite below used that checkout. The first release-planning decision is how a saved offline profile should appear when the launcher cannot verify installation.
- Opened native Qt on Windows with an isolated database. Examined the empty workspace, live, text/image and library pages. At 1160×780 all three pages fit. At 740×600 horizontal scroll ranges were 0, 0 and 56 logical pixels respectively, and vertical ranges were 648, 680 and 561. The live page exposed 13 push buttons at its standard size. Reviewed installer, settings, rehearsal, glossary, quick-bar and overlay behavior against their implementations and prior integration evidence.
- Reproduced conflicting model status by supplying the model-check failure callback after a successful model list on a configured profile. The sidebar showed a connection failure and the live page still offered an enabled start button. With one highlighted library row and zero checkboxes ticked, the count read “เลือก 0 จาก 1” while the approval/deletion target list contained one row.
- A real local `gemma4:e2b` request through the Windows text page translated “Do not open the gate.” as “อย่าเปิดประตู”. `python -m unittest discover -s tests -v` passed 143 tests in 18.337 s. `python -m compileall -q lorelens tests` passed. This review covered desktop behavior. First-time player usability, the revised build over AION 2, FPS and elevated-DPI acceptance remain to be measured.
- The [prioritized Thai UX plan](ROADMAP.md#แผนปรับ-uxui-หลังรีวิว-7-ธันวาคม-2026) records the strengths to retain, the issues to address and acceptance criteria for each iteration.
- During the review the shared working tree also received changes to the quick bar, monitor persistence and Ollama service. A final independent run on this later working tree passed 146 tests in 19.464 s and passed compileall. The visual walkthrough above describes the earlier snapshot.

## Current progress

| Milestone | Status | Next checkpoint |
| --- | --- | --- |
| M0 | Complete and published as `95d6106` | Stable baseline on GitHub |
| M1 | Translation workflow delivered | Expand real-game coverage as additional examples become available |
| M2 | Profiles and reviewed reference library implemented and tested | Real public sources can be imported on user request |
| M3 | Removed 2026-12-06 at the user's direction; only a three-line in-memory scene context remains | — |
| M4 | Standalone UI, settings, diagnostics and Windows ZIP verified | Expand real-game quality coverage with normal use |
| Live | Capture, focus, subtitle ordering and onboarding fixes implemented after the v0.9.0 review | Verify the updated build with a native test window and then an AION 2 playtest |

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

### Real opening-cutscene frames

- Four new user-supplied frames on 2026-12-06 covered a centered title, small subtitles near the bottom, background detail and a three-person movement instruction. Gemma 4 E2B matched the visible words on all four full frames and all four crops. The initial translations changed the casing of `AION Tower`, translated `Bulwark`, and transliterated the other three named terms. The last frame also lost the distinction between three areas and three parts.
- The default AION 2 glossary now uses the spellings visible in the user-supplied frames for `AION Tower`, `Bulwark`, `Balaur`, `Luteros` and `Hithanya`. These entries are spelling and translation preferences. No story events from the screenshots were added to the seed facts. The Gemma 4 E2B text prompt now includes bounded examples for spatial wording when relevant, and the cache revision changed.
- After the changes, a native Windows run imported and cropped all four frames, matched all four transcriptions and preserved all five glossary entries. It kept the physical boundary in the question and the three separate areas in the final instruction. Some Thai phrasing remains literal. The reviewed results reopened in order only in the isolated verification journal. AION 2 was closed before and after inference. Native click-to-ready times were 3.63 s for the first frame and 1.66–1.98 s for the other three. [Real-frame benchmark rows](benchmark.csv)
- `python -m unittest discover -s tests -v` passed 41 tests and `python -m compileall -q lorelens tests` passed. The 30-case synthetic run through `python -m lorelens.benchmark` completed without API errors. The user's screenshots and production journal stayed outside the repository.

### M1 exit gate

- Five distinct user-supplied opening frames are now available, including the frame from the first test. The opening sequence is verified. Development continued at the user's direction with synthetic fixtures and existing screenshots. Broader real quest, dialogue and unclear-text coverage remains open.

## M2 profiles and source library

- The desktop can add and switch game profiles, edit game-specific terms, and queue source notes. Reading a URL requires an explicit user action, public HTTP(S), permitted use and a robots policy check. Page text is previewed, and local Ollama can propose short drafts. Only manually approved introductory reference notes enter translation context through a game-scoped FTS5 search. Drafts and observed player progress remain separate.
- Verified 47 automated tests and syntax compilation. Tests cover private addresses, DNS pinning, redirect and robots checks, visible HTML extraction, source provenance, approved-only retrieval and cache invalidation. A real local Gemma translation used the selected game's approved offline reference. Network behavior was tested with mocked responses.

## M3 session journal

- The Journal page reopens dialogue and story events by game and session. It supports correction, approval, deletion and JSON export. A story event links to reviewed dialogue from the same session. Edits to or deletion of that evidence return the event to draft. When session memory is enabled, only approved events are added to the translation context.
- Verified 50 automated tests and syntax compilation at M3. The tests cover reopening SQLite, evidence scope, deleting linked dialogue, exporting evidence IDs and keeping draft or unrelated events out of the prompt. A later regression test verifies that a legacy SQLite writer can delete dialogue without leaving an approved event with missing evidence.
- Verified the native Windows workflow in an isolated database. A synthetic image was translated using actual local `gemma4:e2b`, the reviewed dialogue was linked to an approved event, and the JSON export carried the correct evidence ID. The event was still available after reopening and was absent from the other game's journal.

## M4 standalone Windows experience

- Reworked the desktop into a two-column translation workspace and separate Library and Journal tabs. The new layout keeps the game, model, session and glossary visible and presents editable Thai and source text beside the screenshot. Settings stores startup preferences and checks the installed Ollama models.
- Native tests moved the window between Windows displays reporting 100% and 125% scaling. The window fit within the destination display, and all three tabs remained accessible. The validation used an isolated journal and synthetic material. Live capture and overlays remain gated. FPS was not measured.
- Added `requirements-lock.txt` and a Windows source archive builder. `python -m lorelens.package` produces `dist/LoreLens-portable.zip`. Verified ZIP integrity and opened the extracted app on Windows with the existing Python 3.12 environment. `python -m unittest discover -s tests -v` passed all 53 tests in the workspace and the extracted copy. `python -m compileall -q lorelens tests` passed. A clean dependency download and standalone EXE installation were outside this verification.

### Remaining evaluation

- Five real opening frames and synthetic cases support regression checks. Broader translation quality will be measured as additional game material becomes available. Production source imports are user-driven. The automated source tests use fixtures rather than reading arbitrary live sites.

### Windows setup follow-up

- Added `Setup-LoreLens.cmd` and `Open-LoreLens.cmd` to the source ZIP, a Thai quickstart and a check before downloading Python packages. The ZIP still requires system Python 3.12, Ollama and a user-installed model.
- Verified from an extracted path with spaces on Windows. Launch before setup showed a setup instruction. A new Python 3.12 environment asked before downloading and still contained only pip after declining. With access to the existing pinned packages, setup completed without asking for a download. The launcher opened and closed the native app cleanly under isolated local storage. Its Thai translation panel returned a translation for the README dialogue using real local `gemma4:e2b`.
- `python -m unittest discover -s tests -v` passed all 53 tests and `python -m compileall -q lorelens tests` passed. The extracted package also passed 53 tests. An approved dependency download, a bundled EXE, and installer upgrade/uninstall behavior are pending. See [the work after M4](ROADMAP.md#work-after-the-standalone-m4-baseline).

### Pre-install review

- Rechecked 53 automated tests, syntax compilation, `pip check`, and ZIP integrity for `LoreLens-Windows.zip`. Actual local `gemma4:e2b` translated a prohibition while preserving the instruction. The Windows desktop opened a synthetic legacy journal and retained its glossary and session boundaries. Copying the SQLite file after closing the app and opening the copy preserved the test journal, approved event, glossary and preferences.
- A desktop check with a mocked `gemma4:e2b`-only Ollama model list reproduced Settings saving the unavailable `gemma3:4b` default after diagnostics. The code changes below address this finding.
- The reviewed dependency lock included PDF and the 132 MB Windows x64 WebEngine wheel. The app uses Qt Core, Gui and Widgets. The reduced dependency set is verified below. [PyPI WebEngine release files](https://pypi.org/project/PySide6-WebEngine/6.12.1.140/#files)
- The full SQLite journal, glossary, and preferences are outside the ZIP. Session JSON exports contain dialogue and events for one session. Document a full backup and recovery procedure, then verify clean install, upgrade and uninstall for the installer candidate with a standard Windows account. No dependencies or models were downloaded for this review.

### Pre-install fixes verified

- The desktop checks local Ollama tags when opening and limits the model menu to the supported tags it finds. It preserves an installed preference and selects an installed option if the old preference is missing. Settings can refresh the list after changes. The Gemma 4-only and no-supported-model cases use mocked tag lists in automation. Native Windows startup also detected both models actually installed on the development host.
- Reduced the pinned packages to Pillow, PySide6 Essentials, and shiboken6. Installed all three into a fresh Python 3.12 environment from locally cached Windows wheels with `setup.ps1 -WheelDirectory <folder>`. `pip check` passed. No new package or model was downloaded. This verifies new Python environments on the existing Windows host.
- **Settings → Back up all data** creates an SQLite snapshot of all local data. The documented restore command refuses to overwrite an existing database or its SQLite sidecar files. The native Windows run backed up the isolated app journal, rejected a restore over it without changing its hash, moved the old data folder aside, and restored the dialogue, linked approved event, approved source note, glossary and preferences.
- `python -m unittest discover -s tests -v` passed 59 tests, including the same suite from the clean environment. `python -m compileall -q lorelens tests` passed. `Open-LoreLens.cmd` opened and closed the extracted app cleanly. Real local `gemma4:e2b` produced Thai for both a pasted prohibition and a synthetic Vision caption. The game and personal data were outside this test.
- The verified source package is `dist/LoreLens-Windows-prerelease.zip`. The Windows `.exe` build and its lifecycle checks on a clean Windows account or VM remain open. The host has Windows packaging utilities but no selected application bundler or configured clean Windows test VM was found.

### Saved-image workflow clarification

- The desktop now labels the file picker **Open image file** and the action enabled after import **Crop image**. The empty preview and crop dialog identify the input as a saved file. This keeps the current workflow clear while live caption capture and overlay remain gated.
- Verified the native Windows file import and crop dialog with a synthetic image. `python -m unittest discover -s tests -v` passed 59 tests, including the disabled crop control before import, and `python -m compileall -q lorelens tests` passed. This was a UI wording change. No new Ollama integration run was needed.

### Play-and-read roadmap updated

- Made reading Thai while playing the primary goal. The next implementation is a timed, standalone subtitle rehearsal using existing and synthetic frames, plus a simpler launch screen. The Windows installer can progress in parallel.
- Reviewed the [Global operation policy](https://www.plaync.com/policy/operation/aion2global/en) and [NC's crash troubleshooting guide](https://help.plaync.com/faq/aion2global?faqNo=7248) on 2026-12-06. The user's region and specific permission for a live capture shortcut or overlay remain unverified. Automatic capture requires permission that covers that mode.
- This update changed the plan only. Live functionality has not been implemented or tested. See [the revised plan and acceptance criteria](ROADMAP.md#work-after-the-standalone-m4-baseline).

### Multi-game discovery

- **Add game** finds titles from the Steam entries in the Windows uninstall registry and from Epic launcher manifests. The local list is read on demand and is not persisted as an inventory. The selected title reuses an existing profile or creates one with its own glossary, notes and journal. Other launchers and games without a recognized record can use **Add by name**. Steam registration can also include utilities. The scan excludes the known utilities encountered in this test.
- Verified two Steam games and one Epic game on native Windows. In isolated application data, the picker selected an Epic title, translated pasted text with actual local `gemma4:e2b`, and saved history isolated from AION 2. Selecting AION 2 and the Epic title again reused their profiles. Manual entry worked with an empty list. No game was opened by LoreLens.
- `python -m unittest discover -s tests -v` passed 62 tests and `python -m compileall -q lorelens tests` passed. Tests cover source deduplication, incomplete and invalid Epic manifests, and adding only the selected game. The source archive is `dist/LoreLens-Windows-multigame.zip`.

### Subtitle rehearsal in the app

- **ลองซับบนภาพ** opens a rehearsal window from the translation page. It plays the built-in synthetic frames or a user-selected ordered set of saved images and draws the Thai caption over the lower part of the image inside LoreLens. Two paces are available: wait for each caption to be read, or change scenes every 4 seconds. At most one request runs. A result that arrives after its scene changed is discarded and the newest frame is translated next. A blank frame clears the caption, and an error stops the sequence until **เริ่มใหม่** is pressed. The window does not capture the screen, register shortcuts or draw over other applications.
- The end of each sequence now reports how many captions appeared in time, how many frames had no text, how many were missed or could not be opened, and the slowest caption time. These counts cover one run only.
- Real local `gemma4:e2b` ran on the four built-in synthetic frames through the actual dialog with the offscreen Qt platform on 2026-12-06. In wait-for-reading mode, captions appeared 0.97–1.19 s after each frame once the model was warm. The cold first request took 11.2 s. With 4-second scene changes, all three captions appeared within 1.02 s, leaving about 3 s of reading time, and the blank frame showed nothing. With 0.3-second scene changes, faster than inference, no caption appeared and the summary reported all four frames as missed. No old caption appeared on a later frame in any of the three runs. These are single-run timings on the development host.
- The user's own run of two AION 2 opening frames, shown in a screenshot, kept `Bulwark` in the Thai caption. Their image files were not available for this verification, so the real-frame timed rehearsal and the 30-segment set planned in the roadmap remain open.
- `python -m unittest discover -s tests -v` passed 68 tests and `python -m compileall -q lorelens tests` passed. Rehearsal tests cover keeping only the latest frame, blank and error handling, closing during inference, missing files and the summary counts.

## 2026-12-06 user-directed simplification

### Memory removed

- At the user's direction, LoreLens no longer keeps dialogue history or story progress. The Journal tab, session field, session-context option, review/save/clear controls, story events, event drafting and the reviewed-result cache were removed. Each request now contains only the current text or image, the game profile's introductory facts, the game glossary and approved notes from the game library. `lorelens/story.py` and `lorelens/journal_panel.py` were deleted.
- Existing `journal` and `story_events` rows in an older SQLite file are left in place but are no longer read or written. A full backup still copies the whole file. The backup and restore check now looks for the `glossary` and `preferences` tables.

### Remembered subtitle region

- **เลือกบริเวณซับ** stores the selected area per game as fractions of the image size. Later saved screenshots of that game are cropped to it automatically before inference, and **ใช้ภาพเต็ม** clears it. The rehearsal window has the same control, crops user-selected frames to the region and places the Thai caption above the original subtitle. Built-in demo frames are always sent whole.
- A web review of PC screen translators on 2026-12-06 found that the common pattern is a user-drawn capture rectangle kept small to avoid HUD text and reduce processing. [Translumo](https://github.com/danily07/translumo) sets its capture area with a drawn rectangle, and [LunaTranslator's OCR guide](https://gitcode.com/GitHub_Trending/lu/LunaTranslator/blob/65051f452620499a16ee9e6d20dca94b15ce566e/docs/en/gooduse/gooduseocr.md) binds the OCR region to the game window. This informed the design; LoreLens still works only on saved files.
- Native Windows run with real local `gemma4:e2b` on 2026-12-06, using two synthetic 1920×1080 frames with menu text at the top and a subtitle near the bottom, in isolated application data. Full frame: 1.48 s. After selecting the region, the same frame took 1.50 s and the transcript contained only the subtitle. The second frame was cropped automatically and translated in 1.59 s, keeping `Bulwark`, `Daeva` and `Balaur`. In rehearsal the Thai caption appeared above the original subtitle. These are single-run timings.

### Thai interface

- Status messages, dialogs, the game library, settings, game picker, subtitle-region dialog, glossary editor and user-facing Ollama, research and storage errors are now in Thai. A few English technical terms remain in parentheses inside error messages.

### Verification

- `python -m unittest discover -s tests -v` passed 63 tests and `python -m compileall -q lorelens tests` passed. Tests cover per-game region storage and resolution scaling, automatic cropping of the next frame, region isolation between games, rehearsal cropping and caption placement, demo frames ignoring the region, and requests carrying no dialogue history.

### Three-line scene context

- At the user's direction, translation again sends the last three successfully translated lines as `previous_lines`, following the pattern of LLM game translators such as [Game-Changing Translator](https://github.com/tomkam1702/OCR-Translator) (0–5 previous subtitles) and [RSTGameTranslation](https://thanhkeke97.github.io/RSTGameTranslation) (configurable previous text with a clear-context control). The lines are kept in memory only. **เริ่มฉากใหม่**, switching games, restarting a rehearsal or closing the app clears them. Blank, unclear and failed results are not added, and **แปลต้นฉบับอีกครั้ง** replaces the misread line instead of using it as its own context. The vision transcription stage does not receive them.
- Real local `gemma4:e2b` on 2026-12-06 compared three synthetic pronoun cases with and without two preceding lines. Latency stayed between 0.11 and 0.20 s warm in both modes. Two cases produced the same Thai pronoun choice either way. In the third, the context version rendered `before nightfall` as `คืนนี้ก่อนที่ฟ้าจะมืด`, adding "tonight", while the version without context was also awkward. This small sample shows no measured quality gain yet. Ambiguous real dialogue is needed to judge it.
- `python -m unittest discover -s tests -v` passed 68 tests and `python -m compileall -q lorelens tests` passed. Added tests cover the three-line limit, skipped blank and unclear results, prompt budget trimming, text-stage-only use, source correction, new scene, game switch and rehearsal restart.

## 2026-12-07 research, repeated frames and Windows installer

### Easier game research

- The game library lists recommended sources from the game profile plus URLs the user added for that game. The user ticks sources, confirms they may read them, and presses **อ่านและสรุปที่เลือก**. Each page is read through the existing validated public-HTTP(S) path and summarized locally into short draft notes with the source URL and date. Nothing is approved automatically.
- Summaries now favour the game world: setting, races, factions, places, deities, creatures and characters, not developers, platforms or release dates. The page text is split into excerpts and the most lore-heavy ones are sent, with words from the game title ignored when scoring so they do not inflate every excerpt.
- **เสนอคำศัพท์จากโน้ต** asks the local model for in-world proper nouns from the selected notes. Only names that appear word-for-word in the notes are offered; the user ticks which to add to the glossary. Terms already in the glossary are skipped.
- The two official AION 2 pages are rendered by JavaScript and return no readable text, so the profile marks them `readable: false` and keeps them for reference only. Two English Wikipedia pages were added as readable sources.
- Python could not verify Wikipedia's certificate on this machine while `curl` could. The Windows certificate store held 13 expired roots, and loading them broke chain building. Research connections now use a TLS 1.2+ context loaded only with unexpired system roots. `expired.badssl.com` and `wrong.host.badssl.com` are still rejected.
- Real local `gemma4:e2b` on 2026-12-07 read both AION Wikipedia pages and produced 18 draft notes about the world (Elysea, Asmodae, the Empyrean Lords and others) and 15 suggested in-world terms in about 17 s. Notes still need human review before approval.

### Repeated subtitle frames

- If a new screenshot or rehearsal frame shows the same subtitle as the last translated one, LoreLens shows the previous result without calling the model. The comparison uses the exact grayscale image that would be sent: frames count as the same only if 2 or fewer pixels differ by more than 64 levels. Any change in model, edited text or glossary also forces a new translation.
- Measured on synthetic 18 px subtitles: identical frames, re-encoded frames and frames with different HUD outside the region differed in 0 pixels; a one-digit or one-word change differed in 13 or more. An earlier downscaled fingerprint missed a one-digit change, so full resolution is used. The threshold is kept strict because showing old Thai for a new line is worse than an extra request.

### Windows installer without Python

- `packaging/build_exe.py` builds a PyInstaller folder app and `dist/LoreLens-Windows-x64.zip` (56 MB zipped, about 137 MB unpacked). No model or Ollama is bundled. Build tools are pinned in `requirements-build.txt`.
- **Install-LoreLens.cmd** installs for the current user only into `%LOCALAPPDATA%\Programs\LoreLens`, adds a Start menu shortcut and a Settings > Apps entry under `HKCU`, needs no administrator rights and downloads nothing. User data stays in `%LOCALAPPDATA%\LoreLens`. The PowerShell scripts are written with a UTF-8 BOM so Windows PowerShell 5.1 shows the Thai messages.
- Native Windows test on 2026-12-07 in an isolated install root, shortcut folder, registry name and application-data folder: install exited 0 with the correct shortcut target and registry values; the installed exe opened `LoreLens · AION 2` with no Python on `PATH`, created its database and closed with exit code 0; installing again replaced the program folder (a stray file was removed) and kept the data; `Uninstall-LoreLens.ps1 -Quiet` removed the program folder, shortcut and registry key and kept the data. The test folder was deleted afterwards.
- An earlier uninstaller that deleted itself through a hidden `cmd` process was flagged by Windows Defender, which removed the script. The uninstaller now deletes the folder directly from PowerShell and no detection occurred in the final run. The exe is not code-signed, so SmartScreen may still warn on first launch.

### Verification

- A flaky rehearsal test exposed a race: when a frame reused the previous result while an older request was still running, that request finishing caused the reused frame to be translated again and its line to enter the scene context twice. The rehearsal now marks a reused frame as answered. A deterministic test reproduces the old behaviour and passes with the fix; the original test passed 30 of 30 repeated runs afterwards.
- `python -m unittest discover -s tests -v` passed 84 tests (three consecutive full runs) and `python -m compileall -q lorelens tests` passed. Added tests cover recommended and user sources per game, batch research with failures, lore excerpt scoring, verbatim-only term suggestions, the filtered TLS context, repeated-frame detection in the translate page and rehearsal, BOM/CRLF installer scripts, and that the installer and uninstaller only remove the program folder, shortcut and uninstall key.

### Open

- Folder watch (translate each new screenshot saved to a chosen folder) is not implemented and awaits the user's decision.
- The 30-segment real-frame rehearsal planned in the roadmap is still open.

## 2026-12-07 live translation while playing

### Decision

- The user asked for translation while playing, without saving screenshots first, as the main feature. A web check on 2026-12-07 found no NC statement that allows or forbids screen translators for AION 2; NC's policy prohibits third-party programs that interfere with the game or give an unfair advantage, and commercial tools that overlay translations on AION 2 exist. The user chose an in-app, per-game confirmation instead of waiting for operator permission, and both a hotkey and an automatic mode. AGENTS.md was updated to this rule; the no-injection, no-hook, no-memory/network, no-input-simulation rules are unchanged.

### What was built

- Tab **แปลสด** (first tab): on-screen subtitle area picker, start/stop, translate now, automatic mode, new scene, caption size and position, editable hotkeys, latest source and Thai, and consent status with revoke. The model selector moved to the top row so it applies to every tab.
- Capture uses `QScreen.grabWindow` for the chosen area only. On this machine (2560×1440 at 100% plus 1920×1200 at 125%), coordinates are relative to each screen in logical pixels and the grab returns device pixels (200×120 logical → 250×150 at 125%).
- The caption window is frameless, always on top, click-through and non-focusable. `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)` worked: a capture of the area under the caption showed the game, not the caption.
- Hotkeys use `RegisterHotKey` with `MOD_NOREPEAT`. A second registration of the same combination is reported as taken. Posting `WM_HOTKEY` to the app thread fired the right action; unknown ids are ignored. A physical key press during a game has not been tested by me.
- Change detection masks bright pixels next to strong contrast. On synthetic 30 px subtitles over freshly randomized dark, mid-tone and bright backgrounds, the same line differed by at most 0.007 of its mask and one changed letter by at least 0.014, so the threshold is 0.010. White text with no outline on a bright background and dark text without a backing box are not detected; the hotkey still works for them. Fully random high-detail backgrounds change as much as text does; automatic mode then translates after at most 1.2 s and suppresses repeated lines, backing off up to 4 s.
- Text that types out is detected as growing (left-aligned: earlier letters kept; centred: text pixels rising by 5% or more) and waited for up to 4 s.

### Measured end to end

- Native Windows run on 2026-12-07 with real local `gemma4:e2b`, the real LoreLens window in isolated application data on the second screen, and a borderless simulated game on the main screen with a moving gradient and drifting shapes behind white outlined centred subtitles, changing every 5 s, including two blank gaps and one line typing out at 25 letters per second. Automatic mode was switched on through the hotkey message path.
- Final run: 5 subtitle lines, 5 model calls, 5 captions, no captions for blank frames. Caption appeared 1.05–1.23 s after a normal line changed (model 0.50–0.64 s). The typing line was translated once, complete, 3.30 s after it began (typing took about 2.2 s). Transcriptions were exact. An earlier run sent the typing line mid-way ("...to the comma"); the growth check fixed that.
- The caption sat above the subtitle area without covering it and was not present in LoreLens's own capture.

### Not verified

- Play in AION 2 itself, its anti-cheat behaviour, real cutscene backgrounds and fonts, exclusive fullscreen, FPS impact, and physical hotkey presses while the game has focus. These need the user's own test.

### Verification

- `python -m unittest discover -s tests -v` passed 107 tests and `python -m compileall -q lorelens tests` passed. Added `tests/test_live.py` covers change and typing detection, hotkey reuse, automatic mode waiting for settled text, latest-frame-only while busy, late results after stop, repeated errors stopping automatic mode, no-text and black-area handling, model warm-up, per-game consent and revoke, region/overlay/hotkey storage and corrupt values, caption placement on a 125% screen with negative coordinates, hotkey parsing and conflicts, and that notice links are limited to web addresses and escaped.

## 2026-12-07 UI redesign

### What changed

- Tabs were replaced by a left sidebar: game and **+ เพิ่มเกม**, the page menu (**แปลสด**, **แปลภาพและข้อความ**, **คลังข้อมูลเกม**), a live-state pill, the model with an Ollama pill (กำลังตรวจ / พร้อมใช้ / ไม่พบโมเดล Gemma / เชื่อมต่อ Ollama ไม่ได้) and **ตั้งค่าและตรวจระบบ**.
- **แปลสด** page: a status card with one big start/stop button, translate-now, automatic and new-scene buttons; a numbered first-time setup (subtitle area, consent, Borderless tip) that marks finished steps; caption settings; the latest Thai line; and the hotkeys shown as keycaps with a **ตั้งปุ่มลัด** dialog that rejects shortcuts without Ctrl/Alt and duplicates.
- New **ซับกลางล่างจอ** preset (12–88% wide, 78–95% high on the primary screen) so live mode can start before the game opens, and a fourth hotkey `Ctrl+Alt+R` that re-picks the area while playing without minimizing LoreLens. A new area resets change tracking.
- **คลังข้อมูลเกม** page: step 1 reads sources, step 2 reviews and approves notes, and manual notes / single-page reading are in a collapsible section that opens when it gets content.
- Columns stack vertically below 880 px of content width.

### Verification

- `python -m unittest discover -s tests -v` passed 110 tests and `python -m compileall -q lorelens tests` passed. New tests cover the preset area and region hotkey (including cancel and per-game isolation), the hotkey dialog validation and re-registration while running, sidebar navigation and column stacking.
- Offscreen screenshots of every page at 1160×780 and 740×600 were reviewed. At 1160×780 every page fits without scrolling (live page 767 px of 780). The Ollama pill showed พร้อมใช้ after a real check against the local Ollama.
- Rebuilt `dist/LoreLens-Windows-x64.zip`. The exe opened as `LoreLens · AION 2` with Python removed from PATH and isolated application data, created the journal and closed with exit code 0.
- Not verified: the new layout at 125%/150% scaling on a physical display and a physical `Ctrl+Alt+R` press while a game has focus.

## 2026-12-07 one-file setup and ready on launch (v0.7.0)

### What changed

- `packaging/build_exe.py` now also builds `dist/LoreLens-Setup-0.7.0.exe` (89 MB, PyInstaller one-file, standard library only). It asks for confirmation, runs the bundled `Install-LoreLens.ps1` hidden, reports failures in Thai, warns when Ollama is not installed and offers to open LoreLens. `--quiet`, `--install-root`, `--shortcut-dir` and `--registry-name` allow silent and isolated installs.
- `Install-LoreLens.ps1` refuses (exit 4) to replace a non-empty folder that has no `LoreLens.exe`, so a mistaken install root cannot wipe user files.
- On launch, if Ollama does not answer, LoreLens starts the installed `ollama.exe serve` bound to 127.0.0.1, waits up to 30 s, lists models and preloads the selected one. The sidebar pill shows กำลังเปิด Ollama… → กำลังโหลดโมเดล… → พร้อมใช้, or the reason it failed. Closing LoreLens stops only an Ollama it started. Settings has a switch for this (on by default) and its Ollama check starts Ollama too when the switch is on.

### Measured on this machine

- Real `ollama.exe` 0.40.21 started by `OllamaService` on a spare port (to leave the user's running Ollama alone): answered after 12.4 s, loaded `gemma4:e2b` in 8.1 s, translated a line in 0.55 s. After `stop()`, both `ollama.exe serve` and its `llama-server.exe` child were gone.
- Setup exe in isolated folders: silent install 9.2 s (exe, shortcut, uninstall entry 0.7.0), upgrade over it 6.1 s, a folder with another file refused with exit 4 and the file kept, the installed exe opened `LoreLens · AION 2` with Python removed from PATH, preloaded the model into the already-running Ollama and closed with exit code 0 without stopping that Ollama; uninstall removed program, shortcut and entry and kept data.
- `python -m unittest discover -s tests -v` passed 120 tests; `python -m compileall -q lorelens tests packaging` passed.

### Not verified

- The setup's dialogs clicked by hand (the dialog path is covered by mocked tests only), SmartScreen on another PC, and auto-start on a PC where the Ollama tray app is installed but quit (only `ollama serve` directly was tested).

## 2026-12-07 game lookup for new games and default model (v0.8.0)

### What changed

- Default model is now `gemma4:e2b` when no model was saved, and the fallback when the saved one is not installed. Basis: the 2026-12-06 benchmark above (meaning 27/30 vs 23/30 for `gemma3:4b`, glossary spellings 9/9 vs 8/9, faster warm latency) and its later use in every live-mode and research check. A model saved in Settings still wins.
- **ค้นหาข้อมูลเกมให้** on the library page, also offered once in a yes/no dialog after adding a new game. It tries `en.wikipedia.org/wiki/<name>_(video_game)` then `/wiki/<name>` (plus a capitalized variant for all-caps names such as AION), keeps the first page that mentions a video game and is not a disambiguation page, adds it to the game's sources and drafts notes. Wikipedia's robots.txt disallows `/w/` (the search API) for crawlers, so LoreLens does not search; it only reads article URLs. It still needs the permission tick (Yes in the dialog sets it) and stores drafts only.
- Pages larger than 512 KB are now cut at 512 KB instead of rejected, so long game articles can be read; the opening of an article is the part that introduces the game.
- The note-drafting prompt now names what counts as later plot (defeats and deaths, true identities, twists, endings, a protagonist origin revealed later) and skips art-style notes.

### Measured

- Lookup on 2026-12-07 found the article for AION 2, Elden Ring, Black Myth: Wukong, Genshin Impact, Final Fantasy XVI, Clair Obscur: Expedition 33 and Hollow Knight in 0.4–1.1 s each, and nothing for a made-up title.
- Lookup plus drafting with real `gemma4:e2b`: Hollow Knight 2.6 s and AION 2 2.2 s, 9 draft notes each. After the prompt change the Hollow Knight drafts no longer said who is defeated, but one still revealed the protagonist's origin. Drafts therefore stay unapproved until the user reviews them.
- Note review table (after the user's screenshot showed one-word-per-line notes and no way to tick many rows): every note has a checkbox, with **เลือกทั้งหมด**, **เลือกเฉพาะร่าง**, a show filter (all / drafts / approved) and a "selected X of Y" count. Approve, delete and term suggestions act on ticked rows, or on highlighted rows when nothing is ticked; rows hidden by the filter are never acted on. Columns are now note / source / status; the source shows the Wikipedia title or site name with the full URL and date in its tooltip, and the note column takes the remaining width. Item-view checkboxes use the same style as other checkboxes. Reviewed in an offscreen screenshot at 1165×810.
- `python -m unittest discover -s tests -v` passed 126 tests; `python -m compileall -q lorelens tests packaging` passed.

## 2026-12-07 quick bar over the game (v0.9.0)

### What changed

- Live page step 4 **ให้รู้จักหน้าต่างเกม** lists visible windows of other programs (title and exe) and stores the chosen exe name per game (`game_exe:<game>`). `GameWatcher` polls the foreground window every 1.2 s: when a known game is in front LoreLens switches to that game (unless live mode is running for another one) and shows the quick bar; when another program is in front the bar hides; LoreLens's own windows change nothing. Reading uses `GetForegroundWindow`, `GetWindowThreadProcessId` and a ToolHelp process snapshot only.
- Quick bar: frameless, top-most, `WindowDoesNotAcceptFocus` (Windows sets `WS_EX_NOACTIVATE`), excluded from capture, 55% opacity until hovered. Buttons: **ลากแปล** (pick area with focus returned to the game, save it, start live mode if needed, translate), **แปลซับ**, **อัตโนมัติ**, **×** (hidden until the game's process exits or **แสดงแถบ** is pressed). Drag at ⠿ to move; the position is saved. If live mode cannot start, the reason shows on the bar for 5 s. The first-time consent still applies; LoreLens comes to the front only to ask it.
- The Ctrl+Alt+R picker now also returns focus to the game.
- The live page's in-game card holds the quick-bar switch, **แสดงแถบ** and **ตั้งปุ่มลัด**; the hotkey status line shows only when a shortcut fails. The page still fits 1160×780 (769 px).

### Measured on Windows (stand-in game `charmap.exe`, isolated app data, real `gemma4:e2b`)

- The picker listed "Character Map · charmap.exe". With it in front the watcher reported the game and the bar appeared top centre at 55% opacity, with `WS_EX_NOACTIVATE`, `WS_EX_TOPMOST` and display affinity 0x11.
- A real mouse click on **อัตโนมัติ** started live mode in automatic mode while Character Map stayed the foreground window.
- A real click on **ลากแปล** then a real mouse drag over the window's top row: the picker took focus, focus went back to Character Map after the drag, the area was saved and "Font : Arial Help" was shown as "ฟอนต์ : Arial ช่วยเหลือ" 0.52 s later.
- **×** hid the bar; after the stand-in exited, the closed state reset.
- `python -m unittest discover -s tests -v` passed 134 tests; `python -m compileall -q lorelens tests packaging` passed.

### Not verified

- AION 2 itself (its exe name, anti-cheat response to the foreground check, whether the bar shows over its borderless window) and exclusive fullscreen, where no top-most window can be shown.

## 2026-12-07 Astra review of v0.9.0

Reviewed commit `20bf520`. Local HEAD matched the output of `git ls-remote origin refs/heads/main 'refs/tags/*0.9.0*'`. The remote returned main only. The Python package, the Windows distribution's VERSION.txt and this machine's installed-program registry entry all reported 0.9.0.

### Verified

- Ran `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` on Windows with Python 3.12.10. All 134 tests passed in 18.689 s. `.\.venv\Scripts\python.exe -m compileall -q lorelens tests` passed. The following additional checks used temporary application data.
- The native Qt desktop opened on the live page. At 1160×780 the page fit without scrolling. At 740×600 it required 609 logical pixels of vertical scrolling and 5 horizontally. On first launch the main action was enabled even while the heading said to select an area first.
- The text page with real local `gemma4:e2b` translated “Do not open the gate.” as “อย่าเปิดประตู” in 1.28 s, including UI dispatch and result display. The same model read the full saved AION 2 “The Last War…” frame in 1.19 s. On that 1906×1066 image the default lower subtitle rectangle contained only black pixels. Running that crop through the normal image pipeline returned no text. These isolated observations do not measure live-game latency.

### Open findings

| Priority | Observed behavior | Next verification |
| --- | --- | --- |
| P1 | The desktop region picker runs before consent. Its implementation snapshots every monitor in full, including when selection is subsequently cancelled. A native Qt test with a picker spy observed one invocation and zero consent prompts on a fresh profile. | Select with a transparent rectangle, request per-game consent before reading pixels and assert no capture on cancel. |
| P1 | When the tracked game loses focus, only the quick bar hides. A synthetic capture probe still received a grab after focus loss and a game-closed event with automatic mode enabled. | Pause capture, hotkeys and caption display on focus loss, then end the session on game exit. Verify switching directly between two tracked games. |
| P1 | With an inference held in flight and two stable blank frames supplied, the live session cleared the caption and then displayed the delayed old result. | Discard work for superseded frames before displaying or adding it to scene context. |
| P1 | A foreground-game event switches profiles despite the disabled game selector during a manual translation. Completing the original request displayed the first game's line and added it to the second game's recent context. | Defer automatic switching while busy or bind result delivery to the originating game and scene. |
| P2 | The first quick-bar consent prompt activates LoreLens. A focus probe observed translation capture requested before game focus was restored. | Return focus to the original game window and verify it is foreground before requesting the first frame. |
| P2 | The empty game-window picker asks the player to refresh but provides no refresh action. Accept closes the dialog with no chosen window. | Provide refresh in place and enable confirmation only for a real selection. |

For a first cutscene, offer a center-title preset alongside the existing lower preset and make the main action resolve the first missing setup step. Keep the current live state and a pause/stop action accessible from the game. Verify the transition from the center title card to lower dialogue using the saved opening frames. Real-game overlay compatibility and FPS remain unverified. This review changed documentation only.

## 2026-12-07 live capture and onboarding fixes

- The region picker now draws a transparent selection frame. It reads no pixels. The updated live notice requires one new confirmation per game. Capture and live hotkeys require the associated executable to be foreground. The live session pauses when it loses focus and ends when the tracked game exits. After a quick-bar drag, immediate translation requires the original game window to regain focus.
- Confirmed changes, blank frames, region changes and pauses invalidate older work. Old results stay out of the caption and scene context. Automatic profile changes preserve open translation work and drafts.
- The main button guides model setup, consent, subtitle area and window association, then arms automatic translation. The window picker refreshes in place. The quick bar switches between the center and lower presets and exposes pause, resume and stop.
- The native Windows UI fit at 1160×780 without scrolling. At 740×600 the columns stacked with vertical scrolling. In a native selector-cancel check, the selector returned without ever calling `QScreen.grabWindow`.
- Real local `gemma4:e2b` translated the saved AION 2 opening card through the center preset in 1.6 s and the following dialogue through the lower preset in 1.1 s. The Windows app rendered the caption and retained `Bulwark`. The test supplied saved frames and simulated game focus and exit. These timings cover the individual model jobs.
- `python -m unittest discover -s tests -v` passed 139 tests. `python -m compileall -q lorelens tests` passed. Foreground behavior in a real game and FPS remain open. The attempt to foreground a separate synthetic Windows process did not reach the live capture path because another app remained foreground.

### Game selection after uninstall

- With no saved startup selection, or when the saved game is absent from Steam and Epic discovery, LoreLens opens to **ยังไม่ได้เลือกเกม**. The game picker refreshes the installed list. Returning to an idle workspace also checks the selected installation. A profile explicitly added by name stays available for games outside supported launchers and for saved screenshots.
- Clearing the selection stops the live session and clears the previous game's workspace, library rows, sources and excerpt from view. Notes and glossary remain in the local database. Choosing the same game by name reopens its profile.
- Native Windows verification used a temporary database with a saved AION 2 preference and a simulated missing installation. The library opened empty, selecting the title by name restored its saved note, and local `gemma4:e2b` translated “Do not open the gate.” as “อย่าเปิดประตู”. The removal scenario used simulated discovery results.
- `python -m unittest discover -s tests -v` passed 142 tests. `python -m compileall -q lorelens tests` passed.


## 2026-12-07 review fixes (v0.9.1)

Reviewed `cb70f59` and fixed what the review found.

- **AION 2 missing from a fresh install.** The installed-game scan reads Steam and Epic only, so AION 2 installed through NC's own launcher was never listed and a saved AION 2 selection was cleared after an update. Profiles that ship with LoreLens (AION 2) now stay listed whether or not a launcher reports them. Listed is not opened, in line with the UX plan in ROADMAP: when no launcher reports AION 2, startup still shows **ยังไม่ได้เลือกเกม** with a hint naming AION 2. Picking it from **เกมที่เล่น** opens its library and records it like a game added by name, so later starts reopen it. User-added games keep the `cb70f59` behaviour. On this machine the Steam scan finds two other games and no AION 2 record, so this path applies.
- **Closing during the Ollama start.** Closing while LoreLens was still starting Ollama (up to 30 s) showed "กำลังแปลอยู่" and refused to close. The window now hides at once, cancels the wait in `OllamaService.ensure`, stops only an Ollama it started, and drops the pending preload. A native check with a stand-in `serve` process that never answered closed in 0.12 s with no message box and the stand-in process stopped. Translation work in progress still blocks closing as before.
- **Quick bar on two monitors.** The saved bar position now records the monitor under the bar's centre. Shown again, the bar returns to that monitor while it is connected, otherwise to the subtitle area's monitor. Verified with a real mouse drag across a 1920×1080 100% monitor and a 1536×960 125% monitor: the bar reported the second monitor and was shown there again.
- **One program, one game.** Choosing a program already assigned to another game moves it to the current game and says so, instead of the last write silently winning in the watcher.
- The live page reads the game's program from the journal once per game instead of on every capture tick.
- README notes that the transparent selector does not freeze the game, so pause a fast subtitle before dragging.
- **Game being downloaded listed as installed.** Steam registers `Steam App <id>` in the Windows uninstall list as soon as a download starts. On this machine NTE: Neverness to Everness had that entry and an empty folder while Steam's `appmanifest_4508340.acf` showed StateFlags 1026 and 275 MB of 90.8 GB downloaded, so LoreLens listed it. Steam games now count only when the app manifest (found from the entry's InstallLocation or the libraries in `libraryfolders.vdf`) has the fully-installed bit 4. Epic manifests whose install folder is gone are skipped. The real scan here now lists Aniimo (Steam, StateFlags 4) and Hogwarts Legacy (Epic, 71 GB on disk) only.
- **Installer manifest.** `install.json` stored the version as a serialised PowerShell object (PSPath, PSDrive...) instead of the text. It is now plain text. The registry entry was not affected.
- Built `dist/LoreLens-Setup-0.9.1.exe`. A quiet install into a temporary folder (own shortcut folder and registry name), an upgrade over it, a launch with temporary data (window open after 8 s) and the uninstaller all succeeded; `install.json` reported `"version": "0.9.1"` and uninstall removed the program, shortcut and registry entry.
- `python -m unittest discover -s tests -v` passed 148 tests. `python -m compileall -q lorelens tests` passed. AION 2 itself, its launcher's install record, exclusive fullscreen and anti-cheat behaviour remain unverified.
