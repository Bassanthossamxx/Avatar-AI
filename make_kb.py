from fpdf import FPDF

class ClinicPDF(FPDF):
    def header(self):
        self.set_font('Arial', 'B', 16)
        self.cell(0, 10, 'Elite Medical Center - Official Services & FAQ', ln=True, align='C')
        self.ln(10)

    def chapter_title(self, title):
        self.set_font('Arial', 'B', 12)
        self.set_fill_color(200, 220, 255)
        self.cell(0, 10, title, ln=True, align='L', fill=True)
        self.ln(5)

    def chapter_body(self, body):
        self.set_font('Arial', '', 11)
        self.multi_cell(0, 8, body)
        self.ln()

# Create PDF object
pdf = ClinicPDF()
pdf.add_page()

# Content
pdf.chapter_title("1. About Our Center")
pdf.chapter_body(
    "Elite Medical Center is a state-of-the-art facility located in the heart of Dubai. "
    "We specialize in general practice, pediatrics, and AI-assisted diagnostics. "
    "Our mission is to provide compassionate, high-quality care to all our patients."
)

pdf.chapter_title("2. Our Services")
pdf.chapter_body(
    "- General Consultation: $50 (30 mins)\n"
    "- Pediatric Checkup: $45 (Including vaccination advice)\n"
    "- Laboratory Tests: Full blood panels and allergy testing\n"
    "- Virtual AI Consultations: $30 (Available 24/7 through our app)"
)

pdf.chapter_title("3. Opening Hours")
pdf.chapter_body(
    "Monday - Thursday: 08:00 AM to 08:00 PM\n"
    "Friday: 08:00 AM to 12:00 PM (Emergency only in afternoon)\n"
    "Saturday - Sunday: 10:00 AM to 04:00 PM"
)

pdf.chapter_title("4. Frequently Asked Questions (FAQ)")
pdf.chapter_body(
    "Q: Who is the head doctor?\n"
    "A: Dr. Yousef Fawzy, a specialist in AI-driven healthcare.\n\n"
    "Q: Do you accept insurance?\n"
    "A: Yes, we accept most major international insurance providers.\n\n"
    "Q: Where is the clinic located?\n"
    "A: Building 5, Healthcare City, Dubai."
)

# Output
file_name = "Elite_Medical_Center_KB.pdf"
pdf.output(file_name)
print(f"✅ Success! PDF created as: {file_name}")