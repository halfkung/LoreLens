# Development roadmap (ordered)
| Milestone | Deliverables | Exit gate |
|---|---|---|
| M0 / v0.1 | Existing starter, Windows setup, model smoke test, error paths, UI review, benchmark 10 synthetic samples | Core tests + actual Windows screenshot/text translation; record model, hardware, results |
| M1 / v0.2 | AION 2 sample corpus (user screenshots), glossary editor, source transcription, context budget, compare Gemma models; optional cache | 30 samples graded; review critical mistakes; choose model based on measured latency/quality |
| M2 / v0.3 | Multi-game profiles, manual URL/note onboarding, approved source facts, FTS5 search, retrieval | Test isolation, blocked sources, prompt injection, spoiler fixtures, offline retrieval |
| M3 / v0.4 | Removed 2026-12-06 at the user's direction. Journal, session memory and story events were taken out; translation uses the glossary and game library only | — |
| M4 / v0.5 | Optional external overlay/capture only if authorized; otherwise improve standalone workflow; settings, packaging, diagnostics | Permission evidence or keep disabled; Windows DPI/multi-monitor tests, benchmark FPS if allowed |

Review each milestone before the next one. Use existing real-game material and synthetic fixtures for development. Expand real-game quality measurements as more examples are available. Model download size is not VRAM usage. If VRAM is limited, use a smaller local vision model or CPU/manual mode.

## Desktop UI plan

1. Keep game and local model visible. Put screenshot and paste controls on the left, with editable Thai and source text on the right.
2. Use a separate Library tab for game research. Keep approval and sources visible where the user makes decisions.
3. Use consistent keyboard access, text contrast, spacing and button hierarchy. Verify the layout on Windows at standard and increased scaling.
4. Ship startup preferences, an Ollama diagnostics check and a source archive with pinned dependencies for the standalone release. Live capture and overlay require the applicable permission and a separate decision.

## Work after the standalone M4 baseline

### เป้าหมายหลัก เล่นไปอ่านซับไทยไป

เริ่มพิสูจน์การใช้งานด้วยคัตซีนเปิดเรื่อง AION 2 แล้วใช้ขั้นตอนเดียวกันกับเกมอื่น ผู้เล่นควรอ่านและเข้าใจบทพูดได้โดยไม่สลับหน้าต่างระหว่างฉาก เมื่อฟีเจอร์ได้รับอนุญาตแล้ว ลำดับใช้งานที่ตั้งไว้คือ

1. **ก่อนเข้าเกม** เปิด LoreLens เลือกเกมจากโปรไฟล์หรือรายชื่อเกมที่ติดตั้ง แล้วเห็นทันทีว่า Ollama กับโมเดลพร้อมหรือยัง เมื่อพร้อมให้เห็นปุ่มเริ่มและปุ่มลัดที่ตั้งไว้
2. **ตั้งครั้งแรก** เลือกบริเวณซับกับตำแหน่งซับไทยจากภาพตัวอย่าง แอปจำการตั้งค่าตามเกม ความละเอียดและสเกลจอ ใช้ซ้ำได้เมื่อเล่นครั้งต่อไป
3. **ระหว่างเล่น** กดปุ่มลัดหนึ่งครั้งเพื่อแปลซับที่เห็น ซับไทยขึ้นกลางล่างเหนือซับเดิม ปรับตำแหน่งและขนาดตัวอักษรได้ในการตั้งค่า แอปไม่แย่งโฟกัสหรือกดปุ่มในเกม มีปุ่มพักหรือหยุดที่เข้าถึงได้ทันที
4. **ทุกบรรทัด** ชื่อเฉพาะยึดคำศัพท์เกม แสดงเมื่ออ่านไม่ชัด และไม่เติมเนื้อเรื่องที่ยังไม่เห็น

หน้าแรกให้เห็นสถานะความพร้อมและปุ่มเริ่มเพียงจุดเดียว โหมดซ้อมและโหมดแปลไฟล์เข้าถึงได้จากหน้านี้ เก็บการตั้งค่า คลังศัพท์ และสมุดบันทึกไว้ในแท็บเดิมเพื่อให้หน้าแปลระหว่างเล่นอ่านง่าย

### ลำดับงาน

| ลำดับ | งาน | เกณฑ์จบ |
|---|---|---|
| 1 | โหมด **ซ้อมซับ** ในหน้าต่าง LoreLens | กดครั้งเดียวแล้วเล่นลำดับภาพที่เตรียมไว้โดยมีซับไทยในหน้าต่างแอป ใช้ภาพเปิดเรื่องที่มีอยู่และภาพจำลองที่กำหนดเวลาได้ ซ้อมซับกลางจอ ซับล่างจอ เส้นจาง และซับเปลี่ยนเร็ว ใช้ Gemma ผ่าน Ollama ในเครื่อง |
| 2 | ปรับจังหวะและคำแปลจากการซ้อม | เตรียมอย่างน้อย 30 ช่วงทดสอบ วัดตั้งแต่ส่งภาพถึงแสดงคำไทย แยกครั้งแรกกับช่วงที่โมเดลพร้อม วัดว่าซับไทยขึ้นทันและเหลือเวลาอ่านเท่าไร ตรวจชื่อเฉพาะ ผู้พูด ทิศทาง ตัวเลข และคำสั่งห้าม ใช้เฉพาะข้อมูลก่อนหรือในฉากที่เห็น |
| เงื่อนไขก่อนโหมดสด | ยืนยันสิทธิ์ตรงกับเกมที่ใช้ | ระบุภูมิภาคและตัวเปิดเกม บันทึกคำตอบหรือเอกสารจากผู้ให้บริการพร้อมวันที่และขอบเขต ว่าอนุญาตจับภาพด้วยปุ่มลัด แสดงซับทับหน้าจอ และใช้โหมดอัตโนมัติหรือไม่ ตรวจสิทธิ์กับการตัดสินใจเปิดใช้ของผู้ใช้ก่อนลงมือหรือทดสอบส่วนที่อ่านจอเกม |
| 3 | ทดลองโหมดสดแบบกดปุ่ม เมื่อได้รับอนุญาต | จับเฉพาะบริเวณที่เลือก แปลในเครื่อง และแสดงในหน้าต่างโปร่งใสภายนอกเกม ทดสอบปุ่มลัดซ้ำ การหยุดทันที การสลับออกจากเกม หน้าต่างแบบไร้ขอบ DPI หลายจอ และวัด FPS เทียบกับฉากเดิมที่ปิดการแปล |
| 4 | ติดตามซับใหม่อัตโนมัติ เมื่อสิทธิ์ครอบคลุม | ส่งแปลเมื่อซับเปลี่ยน ข้ามเฟรมซ้ำ เก็บคิวล่าสุดไม่เกินหนึ่งรายการ และทิ้งผลของซับเก่าที่มาช้า ให้ผู้เล่นอ่านต่อได้โดยไม่ต้องกดแปลทุกบรรทัด |
| งานคู่ขนาน | ตัวติดตั้ง Windows x64 สำหรับบัญชีเดียว | **ทำแล้ว 2026-12-07** เปิดจาก Start menu ได้ ใช้ Ollama และโมเดลที่ผู้ใช้ติดตั้งแยก ทดสอบติดตั้ง อัปเกรด และถอนการติดตั้งในโฟลเดอร์ทดสอบแยกบนเครื่องนี้โดยไม่มี Python ใน PATH และเก็บข้อมูลไว้ ยังไม่ได้ทดสอบบน Windows ที่ติดตั้งใหม่สะอาด และ exe ยังไม่ได้เซ็นชื่อ |
| ถัดไป (รอผู้ใช้ตัดสินใจ) | เฝ้าโฟลเดอร์ภาพ | ผู้ใช้เลือกโฟลเดอร์ที่บันทึกภาพหน้าจอเอง แอปแปลภาพใหม่ในโฟลเดอร์นั้นอัตโนมัติ ไม่จับหน้าจอเอง ไม่แตะเกม |

### เพิ่มเกมใน LoreLens

- รองรับการเลือกเกมที่ติดตั้งผ่าน Steam และ Epic เมื่อกด **Add game** และเพิ่มชื่อเองได้ทุกเกม โปรไฟล์ใหม่เริ่มด้วยกลอสซารีและคลังข้อมูลของตัวเอง
- เพิ่มตัวเปิดเกมอื่นตามที่ใช้จริง โดยอ่านข้อมูลการติดตั้งที่ตัวเปิดเกมมีอยู่แล้ว รักษาการเลือกเกมด้วยตนเองไว้ และทดสอบข้อมูลเฉพาะเกมแยกจากกัน สิทธิ์ของโหมดจับซับสดและแสดงทับหน้าจอต้องตรวจแยกตามเกมและบริการ

### เกณฑ์ก่อนเรียกว่าเล่นไปอ่านไปได้

- ตั้งเป้าช่วงที่โมเดลพร้อมให้ 95% ของคำแปลจากภาพซับที่ตัดแล้วแสดงภายใน 3 วินาที ตัวเลขนี้เป็นเป้าทดสอบ วัดแยกว่าคำแปลแสดงก่อนซับต้นฉบับเปลี่ยนกี่ครั้ง และเหลือเวลาอ่านจริงกี่วินาที นับงานที่ข้ามหรืออ่านไม่ชัดแยกจากงานที่สำเร็จ
- ชุดซ้อมต้องไม่มีคำแปลเก่าขึ้นแทนบรรทัดใหม่ ซับเปล่าต้องไม่สร้างบทพูด และคำสั่งสำคัญต้องคงความหมาย ถ้าผลช้าเกินอ่าน ให้ปรับคิวและทดสอบซ้ำก่อนขยายโหมดสด
- สำหรับ AION 2 Global คู่มือแก้ปัญหาของ NC ระบุว่าโปรแกรมซ้อนหน้าจอบางชนิดอาจทำให้เกมขัดข้อง การตรวจนโยบายและคู่มือครั้งนี้ยังไม่ได้คำยืนยันว่าการจับซับด้วยปุ่มลัดหรือ Overlay แปลภาษาของ LoreLens ใช้ได้บนบริการที่ผู้ใช้เล่น หากยังยืนยันไม่ได้ ให้ทำช่วงซ้อมใน LoreLens ต่อได้ด้วยไฟล์ภาพที่มีอยู่ [นโยบาย AION 2 Global](https://www.plaync.com/policy/operation/aion2global/en) · [คู่มือแก้ปัญหา AION 2 ของ NC](https://help.plaync.com/faq/aion2global?faqNo=7248)

ดูผลที่ทดสอบแล้วและงานที่ยังเปิดอยู่ใน [STATUS.md](STATUS.md)
