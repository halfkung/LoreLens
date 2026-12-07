# LoreLens — Local AI Game Translator & Story Companion
Personal Windows desktop project for AION 2. See [milestone status](docs/STATUS.md) for verification and open issues.

## What works
- **แปลสด** shows Thai captions in a separate click-through window while the selected game is in front. Set up the game once, then use **รอเกมและแปลอัตโนมัติ** before starting a cutscene. See **แปลสดระหว่างเล่น** below.
- Import a user-saved PNG/JPEG/WebP screenshot or paste text. Translation uses local Ollama with the Gemma vision model.
- **เลือกบริเวณซับ** once per game. LoreLens remembers the area as a fraction of the image and crops later screenshots of that game automatically, so menus and HUD text stay out of the request. **ใช้ภาพเต็ม** clears it.
- **คลังข้อมูลเกม** lists recommended sources for the game plus URLs you add. Tick sources, confirm you may read them, and press **อ่านและสรุปที่เลือก**: the local model writes short world-lore notes with the source and date. Approve the notes you trust; approved relevant notes are retrieved locally for translation. **เสนอคำศัพท์จากโน้ต** suggests in-world names found word-for-word in the notes, and you choose which to add to the glossary. **ค้นหาข้อมูลเกมให้** looks the game up on English Wikipedia by its name (article pages only, as Wikipedia's robots.txt allows), adds the page to the game's sources and drafts notes from it; LoreLens offers this once when you add a new game. Reading uses no paid service: pages come from public sites and the summary runs on the local model. Drafts can still contain story spoilers, so approve only what you want used. Each game has its own sources, notes, glossary and settings inside the one local database.
- If a new screenshot shows the same subtitle as the last one, the previous translation is shown again without calling the model.
- **เลือกเกม…** lists installed games from Steam and Epic on Windows. AION 2, whose profile ships with LoreLens, is always listed because it can be installed through NC's own launcher, which the Steam/Epic scan does not read. Pick it once from **เกมที่เล่น** and LoreLens reopens it next time. LoreLens waits for a choice when no startup game was set or a saved game disappears from the installed list. **เพิ่มด้วยชื่อ…** lets you use an unlisted game or reopen its saved library for screenshot translation.
- The last 3 successfully translated lines are sent as context so the model can tell who "he" or "her" refers to. They stay in memory only and are cleared by **เริ่มฉากใหม่**, switching games or closing the app. LoreLens does not save dialogue history or story progress; other game context comes from the glossary and approved notes in the game library.
- Editable source transcription and Thai translation. Correct a misread source and translate it again.
- **ลองซับบนภาพ** plays saved frames in order with the Thai caption above the original subtitle and reports how many captions arrived in time.
- **Settings** lets you set the startup game and model and check the local Ollama connection.
- Localhost-only HTTP client, no cloud API, no game process interaction. Screenshots, live captures and translations are not stored.

## แปลสดระหว่างเล่น

เมนูด้านซ้ายมี 3 หน้า: **แปลสด**, **แปลภาพและข้อความ** และ **คลังข้อมูลเกม** เกมที่เล่น โมเดล และสถานะ Ollama อยู่ใต้เมนู

1. ตั้งเกมเป็นโหมด **Borderless** หรือ **Windowed** ซับไทยจะลอยทับเกมโหมด Fullscreen แบบเต็มจอจริงไม่ได้ และภาพที่จับอาจเป็นสีดำ (ดู **ถ้าเกมเข้าคัตซีนทันที** ด้านล่าง)
2. ในหน้า **แปลสด** เลือกเกมแล้วกด **เตรียมแปลก่อนเล่น** เพื่ออ่านนโยบายและยืนยันความเสี่ยงสำหรับเกมนั้น ไม่ต้องลากกรอบก่อน: แอปใช้ **บริเวณซับมาตรฐานของเกม** ให้เอง (AION 2 มีค่าของเกมเอง เกมอื่นใช้แถบกลางล่างจอ) บนจอที่เกมเปิดอยู่ ถ้ากรอบไม่ตรงซับจริง ค่อยกด **เลือกบนจอ** หรือ `Ctrl+Alt+R` เพื่อลากกรอบโปร่งใสรอบซับ แอปจำกรอบที่ลากแยกตามเกม และกด **ค่าเริ่มต้น** เพื่อกลับไปใช้บริเวณมาตรฐาน กรอบไม่หยุดภาพเกมและไม่อ่านพิกเซลบนจอ ถ้าซับหายเร็วให้หยุดเกมไว้ก่อนลาก
3. เปิดเกมหนึ่งครั้งเพื่อกด **เลือกหน้าต่างเกม** และยืนยันหน้าต่างที่ต้องการ หลังตั้งค่าครบ กด **รอเกมและแปลอัตโนมัติ** แล้วกลับเข้าเกม แอปจะพักเมื่อสลับออกจากหน้าต่างเกม และหยุดเมื่อเกมปิด
4. ใช้ปุ่มลัดระหว่างเล่น
   - `Ctrl+Alt+T` แปลซับตอนนี้
   - `Ctrl+Alt+A` เปิด/ปิดแปลอัตโนมัติ (แปลเมื่อซับเปลี่ยน รอให้ซับที่พิมพ์ทีละตัวขึ้นครบก่อน และซ่อนซับไทยเมื่อซับหายไป)
   - `Ctrl+Alt+H` ซ่อน/แสดงซับไทย
   - `Ctrl+Alt+R` เลือกบริเวณซับใหม่โดยไม่ต้องสลับไปหน้าต่าง LoreLens
   กด **ตั้งปุ่มลัด** เพื่อเปลี่ยน ปุ่มลัดทำงานเมื่อหน้าต่างเกมอยู่ด้านหน้าและการแปลสดทำงาน
5. ปรับขนาดตัวอักษรหรือกด **ลากย้ายตำแหน่ง** เพื่อวางซับไทยที่อื่น อย่าวางหน้าต่าง LoreLens ทับบริเวณซับ

### แถบลัดบนจอเกม

แถบลัดขึ้นเมื่อเกมที่จดจำและยืนยันไว้ขึ้นด้านหน้า
- **ลากแปล** ลากกรอบรอบซับหรือข้อความบนจอ แล้วแปลทันที แอปจำบริเวณนี้ไว้ใช้ต่อ และคืนโฟกัสให้เกม
- **แปลซับ** แปลบริเวณที่จำไว้หนึ่งครั้ง · **อัตโนมัติ** แปลเมื่อซับเปลี่ยน
- **กลางจอ** และ **ซับล่าง** สลับตำแหน่งที่จะอ่าน · **พัก** / **แปลต่อ** ควบคุมการจับภาพ · **หยุด** จบแปลสด
- ลากที่ ⠿ เพื่อย้ายแถบ แอปจำตำแหน่งไว้ · กด × เพื่อปิด แถบจะขึ้นอีกเมื่อเปิดเกมรอบหน้า หรือกด **แสดงแถบ** ในการ์ด **ระหว่างเล่น** · ปิดทั้งหมดได้ที่ช่อง **แถบลัดบนจอเกม**

กดปุ่มบนแถบแล้วเกมยังเป็นหน้าต่างที่ใช้งานอยู่ แถบถูกตั้งให้แยกออกจากภาพที่แอปจับไปแปล การตรวจว่าเกมอยู่หน้าจอใช้ชื่อไฟล์โปรแกรมของหน้าต่างที่อยู่หน้าสุด

### ถ้าเกมเข้าคัตซีนทันที

- สำหรับเกมที่จดจำหน้าต่างไว้แล้ว ให้เลือก **ข้อความกลางจอ** สำหรับการ์ดเปิดเรื่องแบบ AION 2 แล้วกด **รอเกมและแปลอัตโนมัติ** ก่อนเปิดเกม เมื่อซับย้ายลงด้านล่าง กด **ซับล่าง** บนแถบลัด หรือกด `Ctrl+Alt+R` เพื่อลากกรอบใหม่
- ถ้าเกมเปิดมาเป็น Fullscreen ลองกด `Alt+Enter` เกมหลายเกมจะสลับเป็นหน้าต่าง แล้วตั้ง Borderless ในตัวเลือกกราฟิกของเกมครั้งเดียว เกมจะจำค่าไว้ หรือดูคัตซีนรอบแรกไปก่อน แล้วตั้งค่าหลังจบฉาก

LoreLens อ่านเฉพาะพิกเซลในบริเวณที่เลือกด้วยการจับภาพหน้าจอแบบเดียวกับการแชร์จอ ไม่แตะ process หน่วยความจำ ไฟล์ หรือเครือข่ายของเกม ไม่กดปุ่มแทนผู้เล่น ภาพที่จับอยู่ในหน่วยความจำเท่านั้น ซับไทยถูกตั้งให้ไม่ติดในการจับภาพหน้าจอ เพื่อไม่ให้แอปอ่านซับของตัวเองกลับไปแปล จึงไม่ปรากฏในคลิปหรือสตรีมด้วย ระหว่างแปลสด แอปขอให้ Ollama เก็บโมเดลไว้ในหน่วยความจำของการ์ดจอ เพื่อไม่ให้ซับแรกหลังเงียบนานช้า

แปลอัตโนมัติจับการเปลี่ยนจากตัวอักษรสีสว่างที่มีขอบหรือเงา ซึ่งเป็นแบบที่เกมส่วนใหญ่ใช้ ถ้าซับเป็นตัวอักษรสีเข้มที่ไม่มีกล่องรอง หรือตัวขาวไม่มีขอบบนพื้นสว่าง ให้ใช้ปุ่มลัดแทน ถ้าพื้นหลังหลังซับขยับมาก แอปอาจถามโมเดลบ่อยขึ้น แต่จะไม่แสดงบรรทัดเดิมซ้ำ

### ถ้าซับไทยขึ้นไม่ทัน

- **หลังติดตั้งหรืออัปเดตไดรเวอร์การ์ดจอ NVIDIA** การแปลครั้งแรกอาจนาน 1–2 นาที เพราะ CUDA ต้องสร้างโค้ดสำหรับการ์ดจอใหม่ (วัดได้ 70 วินาทีบน RTX 4070 Laptop หลังจากนั้นเหลือไม่ถึง 1 วินาทีต่อบรรทัด) แอปจะรันโมเดลหนึ่งครั้งตอนโหลดโมเดลและตอนเริ่มแปลสดเพื่อจ่ายเวลานี้ก่อนถึงซับจริง ระหว่างรอ แถบลัดบนเกมและหน้าแปลสดจะนับวินาทีให้เห็น ไม่ต้องปิดแอป รอให้เสร็จครั้งเดียว ครั้งต่อไปจะเร็วตามปกติ
- ถ้าอยากช่วยหาสาเหตุ เปิด **บันทึกตัวเลขวิเคราะห์แปลสด** ในหน้าตั้งค่า แอปจะเก็บเฉพาะตัวเลข (เวลาจับภาพ เวลาโมเดล และการตัดสินใจอ่านหรือข้าม) ไว้ที่ `%LOCALAPPDATA%\LoreLens\live-diagnostics.jsonl` ไม่เก็บภาพหรือข้อความในเกม ปิดเมื่อไรก็หยุดเขียน ลบไฟล์ได้ตลอด
- พอซับเกมเปลี่ยนประโยค ซับไทยบรรทัดเดิมจะจางลงแต่ยังอยู่ให้อ่านต่อจนจบ จนกว่าคำแปลบรรทัดใหม่จะมา (ไม่เกิน 6 วินาที)
- เมื่อการ์ดจอว่าง ซับไทยขึ้นหลังซับเกมเปลี่ยนประมาณ 0.8 วินาที (วัดบนเกมจำลอง ดู [STATUS](docs/STATUS.md)) ถ้าช้ากว่า 3 วินาทีติดกันสองบรรทัด แอปจะขึ้นข้อความแนะนำในหน้าแปลสด
- สาเหตุที่พบบ่อยคือเกมใช้การ์ดจอเต็มจนโมเดลต้องรอ ลองลดคุณภาพกราฟิก จำกัด FPS ของเกม (เช่น 60) หรือปิดโปรแกรมอื่นที่ใช้การ์ดจอ (เช่น Wallpaper Engine, วอลเปเปอร์วิดีโอ, เบราว์เซอร์และ Discord ที่เปิดเร่งด้วยการ์ดจอ) และใช้ `gemma4:e2b` ซึ่งเล็กและเร็วกว่า
- **การ์ดจอถูกจำกัดความเร็วเอง** ตรวจได้ด้วย `nvidia-smi --query-gpu=clocks.sm,power.draw,pstate --format=csv -lms 1000` ระหว่างแปล ถ้าความถี่ค้างราว 800–900 MHz ที่ราว 25 W ทั้งที่ใช้งาน 95% ขึ้นไป แปลว่าโหมดพลังงานของเครื่องจำกัดการ์ดจอ (โน้ตบุ๊ก MSI ดูที่ MSI Center → User Scenario ให้เป็น Balanced หรือ Extreme Performance ไม่ใช่ Silent หรือ Super Battery และเสียบสายชาร์จ) แบบนี้ทั้งเกมและการแปลจะช้าลงประมาณครึ่งหนึ่ง
- **การ์ดจอ 8 GB ที่ VRAM เต็มจนเกมกระตุก** เปิด **ประหยัด VRAM ให้เกม** ในหน้าตั้งค่า โมเดลจะใช้ VRAM ราว 1.8 GB แทน 3.0 GB โดยให้ส่วนอ่านภาพทำงานบน CPU แลกกับแปลช้าลงราว 0.8 วินาทีต่อบรรทัด (วัดบน RTX 4070 Laptop)
- ครอบเฉพาะบรรทัดซับ ไม่ต้องครอบทั้งครึ่งจอ ภาพเล็กลงทำให้อ่านเร็วขึ้น และพื้นหลังที่ขยับรบกวนน้อยลง
- บรรทัดที่เคยแปลแล้วในเกมเดียวกันจะใช้คำแปลเดิมทันทีโดยไม่ถามโมเดลซ้ำ ชื่อที่โมเดลอ่านผิดไปหนึ่งตัวอักษร เช่น `Lutheros` จะถูกแก้เป็นตัวสะกดในคำศัพท์เกม (`Luteros`) ก่อนแปล เฉพาะชื่อที่คำศัพท์เกมให้คงไว้ตามต้นฉบับ

### ลบโปรไฟล์ของเกมที่ถอนการติดตั้งแล้ว

กด **เลือกเกม…** เลือกเกมในรายการ แล้วกด **ลบโปรไฟล์…** แอปจะบอกจำนวนโน้ตที่จะหายและถามยืนยันก่อน การลบจะเอาโน้ต คำศัพท์เกม แหล่งข้อมูล บริเวณซับ การยืนยันแปลสด ตำแหน่งซับไทย และโปรแกรมที่ผูกไว้ของเกมนั้นออกจาก LoreLens ย้อนกลับไม่ได้ ถ้าอยากเก็บไว้ให้สำรองข้อมูลในหน้าตั้งค่าก่อน การลบไม่แตะไฟล์ของเกม โปรไฟล์ AION 2 มากับแอป เมื่อลบ ข้อมูลของ AION 2 จะถูกล้างและซ่อนจากรายการ ถ้าจะใช้อีกให้กด **เพิ่มด้วยชื่อ…** แล้วพิมพ์ `AION 2` จะได้คำศัพท์ตั้งต้นของแอปกลับมา เกมที่ตรวจพบจาก Steam/Epic จะหายจากรายการเองหลังถอนการติดตั้งเกม

### เปิดเกมล่าสุดเมื่อเปิดแอป

ค่าเริ่มต้นคือเปิดแอปแล้วเลือกเกมเองทุกครั้ง ถ้าอยากให้แอปเปิดเกมที่ใช้ล่าสุดให้เลย ไปที่ **ตั้งค่าและตรวจระบบ** แล้วติ๊ก **เปิดเกมล่าสุดให้เลยเมื่อเปิด LoreLens** แอปจะเปิดเกมนั้นเมื่อเกมยังอยู่ในรายการ (ตรวจพบจาก Steam/Epic, เป็นโปรไฟล์ในตัว หรือเคยเลือกใช้เป็นโปรไฟล์) เอาติ๊กออกเมื่อไรแอปก็ลืมเกมล่าสุด

## ติดตั้งแบบไม่ต้องมี Python (แนะนำ)

1. ติดตั้ง [Ollama สำหรับ Windows](https://ollama.com/download/windows) แล้วโหลดโมเดลเอง เช่น `ollama pull gemma4:e2b`
2. ดับเบิลคลิก **LoreLens-Setup-<เวอร์ชัน>.exe** แล้วกด OK ติดตั้งเฉพาะบัญชีนี้ ไม่ต้องใช้สิทธิ์ผู้ดูแลระบบ และไม่ดาวน์โหลดอะไร ถ้า Windows SmartScreen เตือน ให้กด **More info** แล้ว **Run anyway** เพราะไฟล์ยังไม่ได้เซ็นชื่อ หรือแตก `LoreLens-Windows-x64.zip` แล้วดับเบิลคลิก **Install-LoreLens.cmd** แทนก็ได้
3. เปิด **LoreLens** จาก Start menu ครั้งต่อไปก็เปิดจาก Start menu ได้เลย

### พร้อมใช้ทันทีที่เปิด

ถ้า Ollama ยังไม่ได้เปิด LoreLens จะเปิด Ollama ที่ติดตั้งไว้ในเครื่องให้เอง (`ollama serve` ฟังเฉพาะ 127.0.0.1) แล้วโหลดโมเดลที่เลือกไว้ล่วงหน้า ป้ายใต้เมนูจะเปลี่ยนจาก **กำลังเปิด Ollama…** เป็น **กำลังโหลดโมเดล…** แล้วเป็น **พร้อมใช้** เมื่อปิด LoreLens แอปจะปิด Ollama ที่แอปเปิดเองให้ด้วย ส่วน Ollama ที่คุณเปิดไว้เอง (เช่นไอคอน Ollama ที่ถาดระบบ) จะไม่ถูกปิด LoreLens ไม่ดาวน์โหลดหรือติดตั้ง Ollama หรือโมเดลให้ ปิดตัวเลือกนี้ได้ใน **ตั้งค่าและตรวจระบบ**

บนเครื่องที่ทดสอบ การเปิด Ollama ใช้ประมาณ 12 วินาที และการโหลด `gemma4:e2b` ประมาณ 8 วินาที ถ้าอยากให้เร็วกว่านี้ ให้ Ollama เปิดพร้อม Windows ตามค่าเริ่มต้นของตัวติดตั้ง Ollama แล้ว LoreLens จะเหลือแค่โหลดโมเดล

โปรแกรมอยู่ที่ `%LOCALAPPDATA%\Programs\LoreLens` ข้อมูลอยู่ที่ `%LOCALAPPDATA%\LoreLens` อัปเกรดโดยติดตั้งเวอร์ชันใหม่ทับ ถอนการติดตั้งจาก Settings > Apps > LoreLens ข้อมูลยังเก็บไว้ ไฟล์ exe ยังไม่ได้เซ็นชื่อ Windows SmartScreen อาจเตือนตอนเปิดครั้งแรก

สร้างชุดติดตั้งเองจากซอร์ส:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe packaging\build_exe.py
```

ผลลัพธ์อยู่ที่ `dist\LoreLens-Setup-<เวอร์ชัน>.exe` และ `dist\LoreLens-Windows-x64.zip`

## เริ่มใช้งานจากซอร์สบน Windows

1. แตก ZIP ไปยังโฟลเดอร์ที่เขียนได้ แล้วเปิดโฟลเดอร์ `LoreLens` ที่อยู่ข้างใน
2. เตรียม [Python 3.12 รุ่น 64 บิตพร้อม Windows launcher](https://www.python.org/downloads/windows/) และ [Ollama สำหรับ Windows](https://ollama.com/download/windows) หากมีอยู่แล้วใช้ของเดิมได้
3. ดับเบิลคลิก **Setup-LoreLens.cmd** ครั้งแรก หากแพ็กเกจ Python ขาดอยู่ โปรแกรมจะถามก่อนดาวน์โหลด
4. เปิด Ollama จาก Start menu แล้วดับเบิลคลิก **Open-LoreLens.cmd** แอปจะแสดงเฉพาะโมเดล Gemma ที่พบในช่อง **Local model** หากเพิ่งเปิด Ollama หรือเพิ่งเพิ่มโมเดล ให้ไปที่ **Settings → Check local Ollama** เพื่อตรวจอีกครั้ง
5. พิมพ์หรือวาง `The scout will meet us at the gate.` แล้วกด **แปลเป็นไทย** สำหรับภาพให้กด **เปิดไฟล์ภาพ** แล้วกด **เลือกบริเวณซับ** ลากกรอบรอบซับครั้งเดียว ภาพถัดไปของเกมเดียวกันจะครอบบริเวณนี้ให้อัตโนมัติ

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

- ไปที่ **Settings → Back up all data** แล้วเลือกชื่อไฟล์ `.sqlite3` ใหม่
- เมื่อต้องการกู้คืน ให้ปิดหน้าต่าง LoreLens ทุกหน้าต่าง แล้วเปลี่ยนชื่อโฟลเดอร์ `%LOCALAPPDATA%\LoreLens` เดิมเป็นชื่ออื่นหากมีอยู่ เพื่อเก็บข้อมูลชุดเดิมไว้ จากนั้นรันคำสั่งด้านล่างในโฟลเดอร์ที่แตก ZIP แล้วเปิดแอปใหม่

```powershell
.\.venv\Scripts\python.exe -m lorelens.backup restore 'D:\LoreLens-backup.sqlite3'
```

คำสั่งกู้คืนต้องรันจากซอร์ส หากติดตั้งแบบ exe ให้ปิด LoreLens แล้วคัดลอกไฟล์สำรองไปเป็น `%LOCALAPPDATA%\LoreLens\journal.sqlite3` แทน

ไฟล์สำรองเก็บคำศัพท์เกม คลังข้อมูลเกม บริเวณซับ และการตั้งค่า

## First test
1. Before playing, test pasted synthetic text: `The scout will meet us at the gate. Do not open it until she arrives.` Verify negation and pronouns.
2. For an opening cutscene, save the frames you want using a capture method the game permits. Import those files after closing the game. Open the images in the order they appeared, or play them with **ลองซับบนภาพ**.
3. Select an installed model, then use **เปิดไฟล์ภาพ**. Click **เลือกบริเวณซับ**, drag around the subtitles and speaker label, and choose **ใช้บริเวณนี้**. The next screenshot of the same game uses that area. **ใช้ภาพเต็ม** forgets it. Click **แปลเป็นไทย** and check the source and Thai. Edit the source and use **แปลต้นฉบับอีกครั้ง** if the model misread it.
4. Record latency shown in the app; see docs/QA.md. Local data path: `%LOCALAPPDATA%\LoreLens\journal.sqlite3`. Delete it while LoreLens is closed to reset the glossary, game library and settings.

## Codex handoff
Open this folder in VS Code or Codex. Read [AGENTS.md](AGENTS.md), [the roadmap](docs/ROADMAP.md) and [the current milestone status](docs/STATUS.md) before making changes.

## Status / known limitations
See [verification results](docs/STATUS.md) and the [local benchmark workflow](docs/QA.md). Review the model's source transcription and warnings. The game profile contains only a small set of introductory facts.

## Game policy
Check https://www.plaync.com/policy/operation/aion2global/en and https://help.plaync.com/faq/aion2global/view?faqNo=7164. NC's policy prohibits third-party programs that interfere with the game or give an unfair advantage, and unauthorized programs can lead to sanctions. As of 2026-12-07 no NC statement was found that allows or forbids screen translators specifically. At the user's decision, live mode is available after a per-game in-app confirmation that shows these links and the account risk; LoreLens cannot verify permission for you. Ask the operator's support if unsure. Do not bypass protection. Personal use does not remove terms or copyright obligations. Store only needed source notes and user-provided materials; do not distribute game assets.
