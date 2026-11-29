import sys
import os
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.enum.text import PP_ALIGN
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE

def create_deck():
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    # Colors
    BG_DARK = RGBColor(11, 19, 36)        # #0b1324
    CARD_BG = RGBColor(22, 36, 61)        # #16243d
    ACCENT_CYAN = RGBColor(56, 189, 248)  # #38bdf8
    PRIMARY_BLUE = RGBColor(2, 132, 199)  # #0284c7
    TEXT_WHITE = RGBColor(255, 255, 255)
    TEXT_MUTED = RGBColor(148, 163, 184) # #94a3b8
    GREEN_COLOR = RGBColor(16, 185, 129)  # #10b981
    WARN_COLOR = RGBColor(245, 158, 11)   # #f59e0b
    CRIT_COLOR = RGBColor(239, 68, 68)    # #ef4444

    blank_layout = prs.slide_layouts[6]

    def add_bg(slide, color=BG_DARK):
        background = slide.background
        fill = background.fill
        fill.solid()
        fill.fore_color.rgb = color

    def add_header(slide, tagline, title, subtitle=None):
        txBox = slide.shapes.add_textbox(Inches(0.8), Inches(0.5), Inches(11.7), Inches(1.5))
        tf = txBox.text_frame
        tf.word_wrap = True
        
        p0 = tf.paragraphs[0]
        p0.text = tagline.upper()
        p0.font.size = Pt(11)
        p0.font.bold = True
        p0.font.color.rgb = PRIMARY_BLUE
        
        p1 = tf.add_paragraph()
        p1.text = title
        p1.font.size = Pt(32)
        p1.font.bold = True
        p1.font.color.rgb = TEXT_WHITE
        p1.space_before = Pt(4)

        if subtitle:
            p2 = tf.add_paragraph()
            p2.text = subtitle
            p2.font.size = Pt(16)
            p2.font.color.rgb = TEXT_MUTED
            p2.space_before = Pt(4)

    def add_slide_number(slide, num):
        txBox = slide.shapes.add_textbox(Inches(11.5), Inches(6.8), Inches(1.0), Inches(0.4))
        tf = txBox.text_frame
        p = tf.paragraphs[0]
        p.text = f"{num:02d} / 16"
        p.font.size = Pt(12)
        p.font.bold = True
        p.font.color.rgb = TEXT_MUTED
        p.alignment = PP_ALIGN.RIGHT

    # -------------------------------------------------------------
    # SLIDE 1: Cover
    # -------------------------------------------------------------
    s1 = prs.slides.add_slide(blank_layout)
    add_bg(s1)
    
    txBox = s1.shapes.add_textbox(Inches(1.0), Inches(2.2), Inches(11.3), Inches(3.5))
    tf = txBox.text_frame
    tf.word_wrap = True
    
    p = tf.paragraphs[0]
    p.text = "OUTPATIENT SCHEDULING & TRIAGE OPTIMIZATION"
    p.font.size = Pt(14)
    p.font.bold = True
    p.font.color.rgb = ACCENT_CYAN

    p = tf.add_paragraph()
    p.text = "TRIAGE FLOW"
    p.font.size = Pt(64)
    p.font.bold = True
    p.font.color.rgb = TEXT_WHITE
    p.space_before = Pt(12)

    p = tf.add_paragraph()
    p.text = "Turning hospital queues into smart, prioritized care."
    p.font.size = Pt(22)
    p.font.color.rgb = TEXT_MUTED
    p.space_before = Pt(16)

    add_slide_number(s1, 1)

    # -------------------------------------------------------------
    # SLIDE 2: The Problem
    # -------------------------------------------------------------
    s2 = prs.slides.add_slide(blank_layout)
    add_bg(s2)
    add_header(s2, "TriageFlow / Product System", "The Problem", "In Indian public hospitals, the sickest patient waits exactly as long as everyone else.")

    # 3 Metric Cards
    metrics = [
        ("1,000s", "Outpatients per hospital, every day", ACCENT_CYAN),
        ("49%", "Wait over 30 minutes for consultation alone", WARN_COLOR),
        ("~45 min", "Average wait for a ~5 minute consultation", CRIT_COLOR)
    ]
    for i, (val, lbl, col) in enumerate(metrics):
        x = Inches(0.8 + i * 3.9)
        shape = s2.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, Inches(2.8), Inches(3.6), Inches(2.2))
        shape.fill.solid()
        shape.fill.fore_color.rgb = CARD_BG
        shape.line.color.rgb = CARD_BG

        tf = shape.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = val
        p.font.size = Pt(36)
        p.font.bold = True
        p.font.color.rgb = col

        p2 = tf.add_paragraph()
        p2.text = lbl
        p2.font.size = Pt(14)
        p2.font.color.rgb = TEXT_MUTED
        p2.space_before = Pt(10)

    # Footer note
    txBox = s2.shapes.add_textbox(Inches(0.8), Inches(5.6), Inches(11.7), Inches(0.8))
    p = txBox.text_frame.paragraphs[0]
    p.text = "Sorted by who arrived first. Never by who needs care most."
    p.font.size = Pt(20)
    p.font.bold = True
    p.font.color.rgb = TEXT_WHITE

    add_slide_number(s2, 2)

    # -------------------------------------------------------------
    # SLIDE 3: Why the Current System Fails
    # -------------------------------------------------------------
    s3 = prs.slides.add_slide(blank_layout)
    add_bg(s3)
    add_header(s3, "TriageFlow / Product System", "Why the current system fails", "A paper token has no idea who is dying.")

    items = ["Routine", "Follow-up", "Routine", "CHEST PAIN", "Routine"]
    for i, item in enumerate(items):
        x = Inches(0.8 + i * 2.35)
        shape = s3.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, Inches(3.0), Inches(2.1), Inches(1.2))
        shape.fill.solid()
        if item == "CHEST PAIN":
            shape.fill.fore_color.rgb = CRIT_COLOR
            shape.line.color.rgb = CRIT_COLOR
        else:
            shape.fill.fore_color.rgb = CARD_BG
            shape.line.color.rgb = CARD_BG
        
        tf = shape.text_frame
        p = tf.paragraphs[0]
        p.text = item
        p.font.size = Pt(15)
        p.font.bold = True
        p.font.color.rgb = TEXT_WHITE
        p.alignment = PP_ALIGN.CENTER

    txBox = s3.shapes.add_textbox(Inches(0.8), Inches(5.2), Inches(11.7), Inches(0.8))
    p = txBox.text_frame.paragraphs[0]
    p.text = "NO PRIORITIZATION   ·   NO MEMORY   ·   NO VISIBILITY"
    p.font.size = Pt(20)
    p.font.bold = True
    p.font.color.rgb = ACCENT_CYAN

    add_slide_number(s3, 3)

    # -------------------------------------------------------------
    # SLIDE 4: The Solution
    # -------------------------------------------------------------
    s4 = prs.slides.add_slide(blank_layout)
    add_bg(s4)
    add_header(s4, "TriageFlow / Product System", "The Solution", "A queue that sorts by urgency. A record that remembers every visit.")

    sols = [
        ("01", "Smart Triage & Queueing", "Priority scored by severity, vitals, age and history."),
        ("02", "Unified Appointment & Record", "Booking and clinical outcome become one object."),
        ("03", "Longitudinal Patient History", "A permanent timeline visible to the next doctor.")
    ]
    for i, (num, title, desc) in enumerate(sols):
        x = Inches(0.8 + i * 3.9)
        shape = s4.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, Inches(2.6), Inches(3.6), Inches(3.2))
        shape.fill.solid()
        shape.fill.fore_color.rgb = CARD_BG
        shape.line.color.rgb = CARD_BG

        tf = shape.text_frame
        tf.word_wrap = True
        p0 = tf.paragraphs[0]
        p0.text = num
        p0.font.size = Pt(18)
        p0.font.bold = True
        p0.font.color.rgb = PRIMARY_BLUE

        p1 = tf.add_paragraph()
        p1.text = title
        p1.font.size = Pt(20)
        p1.font.bold = True
        p1.font.color.rgb = TEXT_WHITE
        p1.space_before = Pt(10)

        p2 = tf.add_paragraph()
        p2.text = desc
        p2.font.size = Pt(14)
        p2.font.color.rgb = TEXT_MUTED
        p2.space_before = Pt(12)

    add_slide_number(s4, 4)

    # -------------------------------------------------------------
    # SLIDE 5: How It Works
    # -------------------------------------------------------------
    s5 = prs.slides.add_slide(blank_layout)
    add_bg(s5)
    add_header(s5, "TriageFlow / Product System", "How it works", "Check-in to record, in one closed loop.")

    steps = [
        ("CHECK-IN", "symptom screen"),
        ("PRIORITY SCORE", "computed & ranked"),
        ("LIVE QUEUE", "sorted by urgency"),
        ("DOCTOR CONSOLE", "context on arrival"),
        ("CONSULTATION NOTE", "diagnosis · tests · meds")
    ]
    for i, (head, sub) in enumerate(steps):
        x = Inches(0.8 + i * 2.35)
        shape = s5.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, Inches(2.8), Inches(2.1), Inches(1.5))
        shape.fill.solid()
        shape.fill.fore_color.rgb = CARD_BG
        shape.line.color.rgb = CARD_BG

        tf = shape.text_frame
        tf.word_wrap = True
        p0 = tf.paragraphs[0]
        p0.text = head
        p0.font.size = Pt(13)
        p0.font.bold = True
        p0.font.color.rgb = TEXT_WHITE

        p1 = tf.add_paragraph()
        p1.text = sub
        p1.font.size = Pt(11)
        p1.font.color.rgb = TEXT_MUTED
        p1.space_before = Pt(6)

    txBox = s5.shapes.add_textbox(Inches(0.8), Inches(5.0), Inches(11.7), Inches(1.2))
    tf = txBox.text_frame
    tf.word_wrap = True
    p0 = tf.paragraphs[0]
    p0.text = "History feeds the next visit's triage score."
    p0.font.size = Pt(16)
    p0.font.bold = True
    p0.font.color.rgb = GREEN_COLOR

    p1 = tf.add_paragraph()
    p1.text = "The loop is the product: each visit becomes context — and the priority signal — for the next one."
    p1.font.size = Pt(15)
    p1.font.color.rgb = TEXT_MUTED
    p1.space_before = Pt(8)

    add_slide_number(s5, 5)

    # -------------------------------------------------------------
    # SLIDE 6: The Triage Score (CORRECTED)
    # -------------------------------------------------------------
    s6 = prs.slides.add_slide(blank_layout)
    add_bg(s6)
    add_header(s6, "TriageFlow / Production Engine", "The Triage Score (Code Aligned)", "Transparent clinical logic, not a black box.")

    # Left formula shape
    shape = s6.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.8), Inches(2.4), Inches(7.5), Inches(4.2))
    shape.fill.solid()
    shape.fill.fore_color.rgb = CARD_BG
    shape.line.color.rgb = ACCENT_CYAN

    tf = shape.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = "priority_score ="
    p.font.size = Pt(15)
    p.font.bold = True
    p.font.color.rgb = ACCENT_CYAN

    code_lines = [
        ("  10.0 × urgency", "1–5, predicted by scikit-learn model or Red-Flag rule"),
        ("+ vulnerability_points", "Seniors +3, Toddlers +3, Pregnancy +3, Disability +2, Distance +2"),
        ("+ wait_aging", "+1 point per 6 minutes waited, capped at +35 pts"),
    ]
    for left, right in code_lines:
        p1 = tf.add_paragraph()
        p1.text = f"{left:<24}  {right}"
        p1.font.size = Pt(13)
        p1.font.color.rgb = TEXT_WHITE
        p1.space_before = Pt(12)

    p_floor = tf.add_paragraph()
    p_floor.text = "\nHARD BREACH GUARANTEE: After 180 min (3 hrs), routine patients auto-promoted to 45.0 pts (just below CRITICAL 50.0), guaranteeing nobody starves."
    p_floor.font.size = Pt(12)
    p_floor.font.bold = True
    p_floor.font.color.rgb = GREEN_COLOR

    # Right column text
    txBox = s6.shapes.add_textbox(Inches(8.6), Inches(2.4), Inches(3.9), Inches(4.2))
    tf2 = txBox.text_frame
    tf2.word_wrap = True

    p0 = tf2.paragraphs[0]
    p0.text = "RED-FLAG BYPASS"
    p0.font.size = Pt(12)
    p0.font.bold = True
    p0.font.color.rgb = CRIT_COLOR

    p1 = tf2.add_paragraph()
    p1.text = "Emergency symptoms (Chest pain, SpO2 < 92%, Infant fever) redirect immediately — before scoring."
    p1.font.size = Pt(13)
    p1.font.color.rgb = TEXT_MUTED
    p1.space_before = Pt(4)

    p2 = tf2.add_paragraph()
    p2.text = "EXPANDABLE + OVERRIDABLE"
    p2.font.size = Pt(12)
    p2.font.bold = True
    p2.font.color.rgb = PRIMARY_BLUE
    p2.space_before = Pt(20)

    p3 = tf2.add_paragraph()
    p3.text = "Staff can inspect every input and override the result with manual priority points."
    p3.font.size = Pt(13)
    p3.font.color.rgb = TEXT_MUTED
    p3.space_before = Pt(4)

    add_slide_number(s6, 6)

    # -------------------------------------------------------------
    # SLIDE 7: The Record
    # -------------------------------------------------------------
    s7 = prs.slides.add_slide(blank_layout)
    add_bg(s7)
    add_header(s7, "TriageFlow / Product System", "The Record", "Every visit stops being a dead end.")

    timeline = [
        ("12 MAR 2026", "Type 2 diabetes", "TEST: HbA1c\nRX: Metformin 500 mg", False),
        ("04 JUN 2026", "Diabetic neuropathy", "TEST: Nerve conduction study\nRX: Pregabalin 75 mg", False),
        ("18 JUL 2026", "Foot ulcer, grade 1", "TEST: Wound swab C/S\nRX: Cefalexin 500 mg", False),
        ("TODAY · CHECK-IN", "Chronic flag active", "TEST: Triage score +10\nRX: All prior visits visible", True),
    ]
    for i, (date_str, title, details, active) in enumerate(timeline):
        x = Inches(0.8 + i * 2.95)
        shape = s7.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, Inches(2.6), Inches(2.75), Inches(3.2))
        shape.fill.solid()
        shape.fill.fore_color.rgb = CARD_BG
        shape.line.color.rgb = ACCENT_CYAN if active else CARD_BG

        tf = shape.text_frame
        tf.word_wrap = True
        p0 = tf.paragraphs[0]
        p0.text = date_str
        p0.font.size = Pt(11)
        p0.font.bold = True
        p0.font.color.rgb = ACCENT_CYAN if active else TEXT_MUTED

        p1 = tf.add_paragraph()
        p1.text = title
        p1.font.size = Pt(16)
        p1.font.bold = True
        p1.font.color.rgb = TEXT_WHITE
        p1.space_before = Pt(8)

        p2 = tf.add_paragraph()
        p2.text = details
        p2.font.size = Pt(12)
        p2.font.color.rgb = TEXT_MUTED
        p2.space_before = Pt(12)

    txBox = s7.shapes.add_textbox(Inches(0.8), Inches(6.0), Inches(11.7), Inches(0.6))
    p = txBox.text_frame.paragraphs[0]
    p.text = "The doctor sees the history. The history raises the priority. The visit writes the next chapter."
    p.font.size = Pt(14)
    p.font.color.rgb = TEXT_MUTED

    add_slide_number(s7, 7)

    # -------------------------------------------------------------
    # SLIDE 8: Section 02 - The Challenges
    # -------------------------------------------------------------
    s8 = prs.slides.add_slide(blank_layout)
    add_bg(s8, color=RGBColor(16, 185, 129)) # Vibrant Green divider

    txBox = s8.shapes.add_textbox(Inches(1.0), Inches(2.2), Inches(11.3), Inches(3.5))
    tf = txBox.text_frame
    p0 = tf.paragraphs[0]
    p0.text = "SECTION 02"
    p0.font.size = Pt(14)
    p0.font.bold = True
    p0.font.color.rgb = RGBColor(4, 18, 31)

    p1 = tf.add_paragraph()
    p1.text = "THE CHALLENGES"
    p1.font.size = Pt(64)
    p1.font.bold = True
    p1.font.color.rgb = RGBColor(255, 255, 255)
    p1.space_before = Pt(12)

    p2 = tf.add_paragraph()
    p2.text = "Four constraints. One architecture that absorbed all of them."
    p2.font.size = Pt(22)
    p2.font.color.rgb = RGBColor(4, 18, 31)
    p2.space_before = Pt(16)

    add_slide_number(s8, 8)

    # -------------------------------------------------------------
    # SLIDE 9: Challenge 01
    # -------------------------------------------------------------
    s9 = prs.slides.add_slide(blank_layout)
    add_bg(s9)
    add_header(s9, "Challenge 01", "Integrate RFID / NFC", "BEFORE → CHANGED → BETTER")

    txBox = s9.shapes.add_textbox(Inches(0.8), Inches(2.4), Inches(11.7), Inches(3.2))
    tf = txBox.text_frame
    tf.word_wrap = True

    sections = [
        ("BEFORE THE CHALLENGE", "Doctor orders MRI digitally, but the patient still hand-fills a form at radiology.", TEXT_MUTED),
        ("CHANGED", "An NFC wearable ring links to patient ID; test orders attach automatically; one tap checks in and auto-fills intake.", TEXT_WHITE),
        ("BETTER", "Extends the existing TestOrder entity. Technicians get a live worklist, not forms.", ACCENT_CYAN)
    ]
    for tag, body, col in sections:
        p0 = tf.add_paragraph()
        p0.text = tag
        p0.font.size = Pt(11)
        p0.font.bold = True
        p0.font.color.rgb = PRIMARY_BLUE
        p0.space_before = Pt(10)

        p1 = tf.add_paragraph()
        p1.text = body
        p1.font.size = Pt(14)
        p1.font.color.rgb = col
        p1.space_before = Pt(2)

    # Net effect box
    shape = s9.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.8), Inches(5.8), Inches(11.7), Inches(0.9))
    shape.fill.solid()
    shape.fill.fore_color.rgb = CARD_BG
    shape.line.color.rgb = CARD_BG
    tf = shape.text_frame
    p = tf.paragraphs[0]
    p.text = "NET EFFECT: One tap replaces a form, a queue, and a second wait."
    p.font.size = Pt(16)
    p.font.bold = True
    p.font.color.rgb = TEXT_WHITE

    add_slide_number(s9, 9)

    # -------------------------------------------------------------
    # SLIDE 10: Challenge 02
    # -------------------------------------------------------------
    s10 = prs.slides.add_slide(blank_layout)
    add_bg(s10)
    add_header(s10, "Challenge 02", "A semiconductor shortage. No chips available.", "BEFORE → CHANGED → BETTER")

    txBox = s10.shapes.add_textbox(Inches(0.8), Inches(2.4), Inches(11.7), Inches(3.2))
    tf = txBox.text_frame
    tf.word_wrap = True

    sections = [
        ("BEFORE THE CHALLENGE", "Wearable rings and readers were required nationwide — suddenly impossible.", TEXT_MUTED),
        ("CHANGED", "Credential is type-tagged nfc | qr. Swap the physical form to a camera-readable QR; backend unchanged.", TEXT_WHITE),
        ("BETTER", "Zero chip inventory; camera-readable QR works in resource-constrained clinics; both remain supported.", ACCENT_CYAN)
    ]
    for tag, body, col in sections:
        p0 = tf.add_paragraph()
        p0.text = tag
        p0.font.size = Pt(11)
        p0.font.bold = True
        p0.font.color.rgb = PRIMARY_BLUE
        p0.space_before = Pt(10)

        p1 = tf.add_paragraph()
        p1.text = body
        p1.font.size = Pt(14)
        p1.font.color.rgb = col
        p1.space_before = Pt(2)

    shape = s10.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.8), Inches(5.8), Inches(11.7), Inches(0.9))
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor(60, 20, 20)
    shape.line.color.rgb = CRIT_COLOR
    tf = shape.text_frame
    p = tf.paragraphs[0]
    p.text = "TRADE-OFF WE OWN: A QR can be screenshotted. Production fix: a short-lived rotating token, expiring after first scan."
    p.font.size = Pt(13)
    p.font.bold = True
    p.font.color.rgb = TEXT_WHITE

    add_slide_number(s10, 10)

    # -------------------------------------------------------------
    # SLIDE 11: Challenge 03
    # -------------------------------------------------------------
    s11 = prs.slides.add_slide(blank_layout)
    add_bg(s11)
    add_header(s11, "Challenge 03", "A hard cap of ₹1,500 / month for all APIs", "BEFORE → CHANGED → BETTER")

    txBox = s11.shapes.add_textbox(Inches(0.8), Inches(2.4), Inches(7.5), Inches(3.2))
    tf = txBox.text_frame
    tf.word_wrap = True

    sections = [
        ("BEFORE THE CHALLENGE", "SMS alerts at ₹0.16–0.25 per message scale beyond the cap.", TEXT_MUTED),
        ("CHANGED", "Push is free and default; walk-ins use the live queue display; SMS is fallback only for priority patients.", TEXT_WHITE),
        ("BETTER", "Realistic spend: ₹200–500. The fallback becomes a robust multi-channel alert strategy.", ACCENT_CYAN)
    ]
    for tag, body, col in sections:
        p0 = tf.add_paragraph()
        p0.text = tag
        p0.font.size = Pt(11)
        p0.font.bold = True
        p0.font.color.rgb = PRIMARY_BLUE
        p0.space_before = Pt(10)

        p1 = tf.add_paragraph()
        p1.text = body
        p1.font.size = Pt(14)
        p1.font.color.rgb = col
        p1.space_before = Pt(2)

    # Circle stat
    shape = s11.shapes.add_shape(MSO_SHAPE.OVAL, Inches(8.8), Inches(2.4), Inches(3.5), Inches(3.5))
    shape.fill.solid()
    shape.fill.fore_color.rgb = CARD_BG
    shape.line.color.rgb = GREEN_COLOR
    tf = shape.text_frame
    p0 = tf.paragraphs[0]
    p0.text = "₹200–500"
    p0.font.size = Pt(30)
    p0.font.bold = True
    p0.font.color.rgb = GREEN_COLOR
    p0.alignment = PP_ALIGN.CENTER

    p1 = tf.add_paragraph()
    p1.text = "REALISTIC MONTHLY SPEND"
    p1.font.size = Pt(10)
    p1.font.bold = True
    p1.font.color.rgb = TEXT_MUTED
    p1.alignment = PP_ALIGN.CENTER

    shape = s11.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.8), Inches(6.0), Inches(11.7), Inches(0.8))
    shape.fill.solid()
    shape.fill.fore_color.rgb = CARD_BG
    shape.line.color.rgb = CARD_BG
    tf = shape.text_frame
    p = tf.paragraphs[0]
    p.text = "THE PRINCIPLE: We triage patients by urgency. We triaged our API spend exactly the same way."
    p.font.size = Pt(14)
    p.font.bold = True
    p.font.color.rgb = TEXT_WHITE

    add_slide_number(s11, 11)

    # -------------------------------------------------------------
    # SLIDE 12: Challenge 04
    # -------------------------------------------------------------
    s12 = prs.slides.add_slide(blank_layout)
    add_bg(s12)
    add_header(s12, "Challenge 04", "Every user sees live state — and it must be true", "BEFORE → CHANGED → BETTER")

    txBox = s12.shapes.add_textbox(Inches(0.8), Inches(2.4), Inches(11.7), Inches(3.2))
    tf = txBox.text_frame
    tf.word_wrap = True

    sections = [
        ("BEFORE THE CHALLENGE", "A wait estimate calculated once at check-in quickly becomes stale.", TEXT_MUTED),
        ("CHANGED", "Every surface reads one live queue record, never cached; shows an honest 25–35 min range, recomputed each view.", TEXT_WHITE),
        ("BETTER", "The range absorbs emergency reorderings. Every response is timestamped.", ACCENT_CYAN)
    ]
    for tag, body, col in sections:
        p0 = tf.add_paragraph()
        p0.text = tag
        p0.font.size = Pt(11)
        p0.font.bold = True
        p0.font.color.rgb = PRIMARY_BLUE
        p0.space_before = Pt(10)

        p1 = tf.add_paragraph()
        p1.text = body
        p1.font.size = Pt(14)
        p1.font.color.rgb = col
        p1.space_before = Pt(2)

    shape = s12.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.8), Inches(5.8), Inches(11.7), Inches(0.9))
    shape.fill.solid()
    shape.fill.fore_color.rgb = CARD_BG
    shape.line.color.rgb = CARD_BG
    tf = shape.text_frame
    p = tf.paragraphs[0]
    p.text = "NET EFFECT: Truthful by construction, not by luck."
    p.font.size = Pt(16)
    p.font.bold = True
    p.font.color.rgb = TEXT_WHITE

    add_slide_number(s12, 12)

    # -------------------------------------------------------------
    # SLIDE 13: Continuity
    # -------------------------------------------------------------
    s13 = prs.slides.add_slide(blank_layout)
    add_bg(s13)
    add_header(s13, "TriageFlow / Product System", "Continuity", "Nothing was rebuilt. Everything adapted.")

    cont = [
        ("01 · NFC", "Extended TestOrder entity"),
        ("02 · CHIP SHORTAGE", "Swapped Credential field"),
        ("03 · ₹1,500 API CAP", "Re-tiered notification layer"),
        ("04 · LIVE TRUE STATE", "Tightened real-time layer")
    ]
    for i, (title, sub) in enumerate(cont):
        row = i // 2
        col = i % 2
        x = Inches(0.8 + col * 5.9)
        y = Inches(2.6 + row * 1.6)
        shape = s13.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, Inches(5.6), Inches(1.3))
        shape.fill.solid()
        shape.fill.fore_color.rgb = CARD_BG
        shape.line.color.rgb = CARD_BG
        tf = shape.text_frame
        p0 = tf.paragraphs[0]
        p0.text = title
        p0.font.size = Pt(15)
        p0.font.bold = True
        p0.font.color.rgb = ACCENT_CYAN

        p1 = tf.add_paragraph()
        p1.text = sub
        p1.font.size = Pt(13)
        p1.font.color.rgb = TEXT_WHITE
        p1.space_before = Pt(4)

    txBox = s13.shapes.add_textbox(Inches(0.8), Inches(6.0), Inches(11.7), Inches(0.6))
    p = txBox.text_frame.paragraphs[0]
    p.text = "Every pivot cost hours, not rewrites."
    p.font.size = Pt(16)
    p.font.bold = True
    p.font.color.rgb = TEXT_MUTED

    add_slide_number(s13, 13)

    # -------------------------------------------------------------
    # SLIDE 14: Real-world feasibility
    # -------------------------------------------------------------
    s14 = prs.slides.add_slide(blank_layout)
    add_bg(s14)
    add_header(s14, "TriageFlow / Product System", "Real-world feasibility", "Built for the hospital that cannot afford to change everything at once.")

    feas = [
        ("01", "PHASED ROLLOUT", "Start software-only triage. Add credentials department by department after trust is established."),
        ("02", "HARDWARE-AGNOSTIC", "NFC where readers exist; QR where they don't. Budget chooses the credential."),
        ("03", "ALONGSIDE NATIONAL RAILS", "Designed to integrate with ABDM / ABHA health IDs — not compete.")
    ]
    for i, (num, title, desc) in enumerate(feas):
        x = Inches(0.8 + i * 3.9)
        shape = s14.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, Inches(2.6), Inches(3.6), Inches(3.4))
        shape.fill.solid()
        shape.fill.fore_color.rgb = CARD_BG
        shape.line.color.rgb = CARD_BG

        tf = shape.text_frame
        tf.word_wrap = True
        p0 = tf.paragraphs[0]
        p0.text = num
        p0.font.size = Pt(18)
        p0.font.bold = True
        p0.font.color.rgb = PRIMARY_BLUE

        p1 = tf.add_paragraph()
        p1.text = title
        p1.font.size = Pt(16)
        p1.font.bold = True
        p1.font.color.rgb = TEXT_WHITE
        p1.space_before = Pt(8)

        p2 = tf.add_paragraph()
        p2.text = desc
        p2.font.size = Pt(13)
        p2.font.color.rgb = TEXT_MUTED
        p2.space_before = Pt(10)

    add_slide_number(s14, 14)

    # -------------------------------------------------------------
    # SLIDE 15: Impact
    # -------------------------------------------------------------
    s15 = prs.slides.add_slide(blank_layout)
    add_bg(s15)
    add_header(s15, "TriageFlow / Product System", "Impact", "What changes on day one.")

    impacts = [
        ("01", "SICKEST SEEN FIRST", "Clinical urgency, not arrival time.", ACCENT_CYAN),
        ("02", "NO REPEATED HISTORIES", "Doctors treat informed patients.", GREEN_COLOR),
        ("70%", "UP TO 70% SHORTER WAITS", "Consistent with comparable digital OPD queues.", WARN_COLOR),
        ("04", "EVERY VISIT BECOMES DATA", "Wait-time and throughput visibility.", RGBColor(167, 139, 250))
    ]
    for i, (stat, title, desc, col) in enumerate(impacts):
        row = i // 2
        col_idx = i % 2
        x = Inches(0.8 + col_idx * 5.9)
        y = Inches(2.6 + row * 1.7)
        shape = s15.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, Inches(5.6), Inches(1.5))
        shape.fill.solid()
        shape.fill.fore_color.rgb = CARD_BG
        shape.line.color.rgb = CARD_BG

        tf = shape.text_frame
        tf.word_wrap = True
        p0 = tf.paragraphs[0]
        p0.text = f"{stat}  {title}"
        p0.font.size = Pt(16)
        p0.font.bold = True
        p0.font.color.rgb = col

        p1 = tf.add_paragraph()
        p1.text = desc
        p1.font.size = Pt(13)
        p1.font.color.rgb = TEXT_MUTED
        p1.space_before = Pt(6)

    add_slide_number(s15, 15)

    # -------------------------------------------------------------
    # SLIDE 16: Closing
    # -------------------------------------------------------------
    s16 = prs.slides.add_slide(blank_layout)
    add_bg(s16)

    txBox = s16.shapes.add_textbox(Inches(1.0), Inches(2.0), Inches(11.3), Inches(4.0))
    tf = txBox.text_frame
    p0 = tf.paragraphs[0]
    p0.text = "TRIAGE FLOW"
    p0.font.size = Pt(64)
    p0.font.bold = True
    p0.font.color.rgb = ACCENT_CYAN

    p1 = tf.add_paragraph()
    p1.text = "A queue that knows who needs care most.\nA record that never forgets."
    p1.font.size = Pt(24)
    p1.font.bold = True
    p1.font.color.rgb = TEXT_WHITE
    p1.space_before = Pt(14)

    p2 = tf.add_paragraph()
    p2.text = "Four challenges. Zero rewrites. One system that got stronger each round."
    p2.font.size = Pt(16)
    p2.font.color.rgb = TEXT_MUTED
    p2.space_before = Pt(20)

    add_slide_number(s16, 16)

    output_path = os.path.join(os.getcwd(), "TriageFlow_Presentation.pptx")
    prs.save(output_path)
    print(f"SUCCESS: Created PowerPoint presentation at {output_path}")

if __name__ == "__main__":
    create_deck()
