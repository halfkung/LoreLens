# LoreLens — Local AI Game Translator & Story Companion
Personal Windows desktop project for AION 2. See [milestone status](docs/STATUS.md) for verification and open issues.

## What works
- Import a user-saved PNG/JPEG/WebP screenshot, crop it in LoreLens if needed, or paste text. Translation uses local Ollama with the Gemma vision model.
- **Library** lets you switch game profiles, edit a game-specific glossary and review introductory source notes. Approved relevant notes are retrieved locally for translation.
- **Add game** lists installed games from Steam and Epic on Windows. Select one to use its profile, or choose **Add by name** for games that the list did not find.
- Editable source transcription and Thai translation. Reviewed results and the session cache are stored in the local SQLite journal.
- **Journal** lets you reopen and edit dialogue, approve events tied to reviewed evidence and export one session as JSON.
- **Settings** lets you set the startup game and model, choose whether to use session context and check the local Ollama connection.
- Localhost-only HTTP client, no cloud API, no game process interaction. Source image is not copied to the journal.

## เริ่มใช้งานบน Windows

1. แตก ZIP ไปยังโฟลเดอร์ที่เขียนได้ แล้วเปิดโฟลเดอร์ `LoreLens` ที่อยู่ข้างใน
2. เตรียม [Python 3.12 รุ่น 64 บิตพร้อม Windows launcher](https://www.python.org/downloads/windows/) และ [Ollama สำหรับ Windows](https://ollama.com/download/windows) หากมีอยู่แล้วใช้ของเดิมได้
3. ดับเบิลคลิก **Setup-LoreLens.cmd** ครั้งแรก หากแพ็กเกจ Python ขาดอยู่ โปรแกรมจะถามก่อนดาวน์โหลด
4. เปิด Ollama จาก Start menu แล้วดับเบิลคลิก **Open-LoreLens.cmd** แอปจะแสดงเฉพาะโมเดล Gemma ที่พบในช่อง **Local model** หากเพิ่งเปิด Ollama หรือเพิ่งเพิ่มโมเดล ให้ไปที่ **Settings → Check local Ollama** เพื่อตรวจอีกครั้ง
5. พิมพ์หรือวาง `The scout will meet us at the gate.` แล้วกด **Translate locally** สำหรับภาพให้กด **Open image file** เพื่อเลือกไฟล์ที่บันทึกไว้ ใช้ **Crop image** เมื่อต้องการเลือกเฉพาะซับในไฟล์นั้น ตรวจคำแปลกับต้นฉบับก่อนบันทึกลง Journal

สำหรับฉากในเกม ให้บันทึกภาพด้วยวิธีที่เกมอนุญาต แล้วปิดเกมก่อนเปิดไฟล์ใน LoreLens โหมดจับซับและแสดงคำแปลทับเกมยังอยู่ในแผน

ถ้าเล่นเกมอื่น ให้กด **Add game** เลือกชื่อเกมที่พบ แล้วกด **Use selected game** แอปจะใช้โปรไฟล์เดิมถ้ามี และจะเพิ่มเฉพาะเกมที่คุณเลือก หากเล่นผ่านตัวเปิดอื่นให้ใช้ **Add by name**

หากยังไม่มีโมเดล ให้เลือกดาวน์โหลดเอง เช่น `ollama pull gemma3:4b` หรือ `ollama pull gemma4:e2b` ซึ่งใช้ในรอบทดสอบภาพเปิดเรื่องล่าสุด แอปจะใช้โมเดลที่บันทึกไว้เมื่อยังมีอยู่ หรือเลือกโมเดลที่รองรับจากที่ตรวจพบ การอ่าน URL ใหม่ใน Library ใช้อินเทอร์เน็ตเมื่อผู้ใช้สั่งอ่าน [เงื่อนไขการใช้ Gemma](https://ai.google.dev/gemma/terms)

### PowerShell alternative

```powershell
py -3.12 --version
ollama --version
ollama list
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1 -Interactive
powershell -NoProfile -ExecutionPolicy Bypass -File .\run.ps1
```

Pass `-InstallDependencies` to authorize the pinned Python packages without a prompt. To install from saved wheels, pass `-WheelDirectory 'D:\LoreLens-wheels'`. Setup uses that folder without contacting a package index. The `.cmd` launchers and the commands above scope `ExecutionPolicy Bypass` to their PowerShell process.

## Standalone Windows package

Build the source ZIP with `.\.venv\Scripts\python.exe -m lorelens.package`. The archive contains the double-click launchers, app source and dependency versions. System Python, Ollama and an installed model are separate prerequisites. User journals stay in `%LOCALAPPDATA%\LoreLens` and reopen when launching from a newer ZIP. Run setup in the newly extracted folder to give it its own Python environment. Back up all data before testing an upgrade.

## สำรองและกู้คืนข้อมูล

- ไปที่ **Settings → Back up all data** แล้วเลือกชื่อไฟล์ `.sqlite3` ใหม่ ไฟล์นี้เก็บทุกเซสชัน กลอสซารี โปรไฟล์เกม คลังโน้ต เหตุการณ์ และการตั้งค่า
- เมื่อต้องการกู้คืน ให้ปิดหน้าต่าง LoreLens ทุกหน้าต่าง แล้วเปลี่ยนชื่อโฟลเดอร์ `%LOCALAPPDATA%\LoreLens` เดิมเป็นชื่ออื่นหากมีอยู่ เพื่อเก็บข้อมูลชุดเดิมไว้ จากนั้นรันคำสั่งด้านล่างในโฟลเดอร์ที่แตก ZIP แล้วเปิดแอปใหม่

```powershell
.\.venv\Scripts\python.exe -m lorelens.backup restore 'D:\LoreLens-backup.sqlite3'
```

**Export session** ใน Journal ใช้ส่งออกบทพูดและเหตุการณ์ของเซสชันเดียวเป็น JSON หากต้องการย้ายข้อมูลทั้งหมดให้ใช้ไฟล์สำรอง `.sqlite3`

## First test
1. Before playing, test pasted synthetic text: `The scout will meet us at the gate. Do not open it until she arrives.` Verify negation and pronouns.
2. For an opening cutscene, save the frames you want using a capture method the game permits. Import those files after closing the game. Use one session for the cutscene and open its images in the order they appeared.
3. Select an installed model, then use **Open image file**. For small subtitles or to exclude menu text, click **Crop image**, drag around the subtitles and use **Use crop**. **Use full image** restores the whole frame. Click **Translate locally** and check the source and Thai. Edit the source and use **Translate edited source** if needed. Tick the review box after checking both fields, then save.
4. Record latency shown in the app; see docs/QA.md. Journal path: `%LOCALAPPDATA%\LoreLens\journal.sqlite3`. Clear a session in the app or delete the DB while closed to reset all local history.

## Codex handoff
Open this folder in VS Code or Codex. Read [AGENTS.md](AGENTS.md), [the roadmap](docs/ROADMAP.md) and [the current milestone status](docs/STATUS.md) before making changes.

## Status / known limitations
See [verification results](docs/STATUS.md) and the [local benchmark workflow](docs/QA.md). Review the model's source transcription, warnings and Thai before saving. The journal stores selected results and the game profile contains only a small set of introductory facts.

## Game policy
Check https://www.plaync.com/policy/operation/aion2global/en and https://help.plaync.com/faq/aion2global/view?faqNo=7164. Unauthorized programs can lead to sanctions. There is no verified blanket permission for overlays/capture. Keep live modes disabled until the relevant regional operator confirms permitted use. Do not bypass protection. Personal use does not remove terms or copyright obligations. Store only needed source notes and user-provided materials; do not distribute game assets.
