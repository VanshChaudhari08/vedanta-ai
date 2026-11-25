import os
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter, A4
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether, HRFlowable
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.pdfgen import canvas

PDF_OUTPUT_PATH = r"d:\vedanta.ai\Vedanta_AI_Data_Dictionary.pdf"


class NumberedCanvas(canvas.Canvas):
    """Canvas for adding page numbers 'Page X of Y' and header/footer styling."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_header_footer(num_pages)
            super().showPage()
        super().save()

    def draw_header_footer(self, page_count):
        self.saveState()
        self.setFont("Helvetica-Bold", 8)
        self.setFillColor(colors.HexColor("#64748b"))

        # Top Running Header (Pages > 1)
        if self._pageNumber > 1:
            self.drawString(36, 810, "Vedanta.ai — PostgreSQL System Data Dictionary")
            self.drawRightString(559, 810, "plant_disease_db Schema Specification")
            self.setStrokeColor(colors.HexColor("#e2e8f0"))
            self.setLineWidth(0.5)
            self.line(36, 804, 559, 804)

        # Bottom Running Footer
        self.setFont("Helvetica", 8)
        self.drawString(36, 25, "Confidential — Vedanta.ai Platform Systems")
        page_text = f"Page {self._pageNumber} of {page_count}"
        self.drawRightString(559, 25, page_text)
        self.setStrokeColor(colors.HexColor("#e2e8f0"))
        self.setLineWidth(0.5)
        self.line(36, 35, 559, 35)

        self.restoreState()


def build_pdf():
    doc = SimpleDocTemplate(
        PDF_OUTPUT_PATH,
        pagesize=A4,
        leftMargin=36,
        rightMargin=36,
        topMargin=45,
        bottomMargin=45
    )

    styles = getSampleStyleSheet()

    # Custom Palette
    PRIMARY = colors.HexColor("#0f5132")      # Deep Emerald Green
    SECONDARY = colors.HexColor("#1e293b")    # Slate Dark Body
    MUTED = colors.HexColor("#64748b")        # Muted Subtitle
    ACCENT = colors.HexColor("#16a34a")       # Bright Leaf Green
    HEADER_BG = colors.HexColor("#0f5132")    # Table Header BG
    ALT_BG = colors.HexColor("#f8fafc")       # Alternating Row BG

    # Custom Paragraph Styles
    title_style = ParagraphStyle(
        'DocTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=24,
        leading=28,
        textColor=PRIMARY,
        spaceAfter=4
    )

    subtitle_style = ParagraphStyle(
        'DocSubtitle',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=11,
        leading=14,
        textColor=MUTED,
        spaceAfter=15
    )

    h1_style = ParagraphStyle(
        'SectionH1',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=15,
        leading=18,
        textColor=PRIMARY,
        spaceBefore=14,
        spaceAfter=8,
        keepWithNext=True
    )

    h2_style = ParagraphStyle(
        'TableH2',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=11,
        leading=14,
        textColor=SECONDARY,
        spaceBefore=10,
        spaceAfter=4,
        keepWithNext=True
    )

    desc_style = ParagraphStyle(
        'TableDesc',
        parent=styles['Normal'],
        fontName='Helvetica-Oblique',
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#334155"),
        spaceAfter=6
    )

    th_style = ParagraphStyle(
        'TH',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8,
        leading=10,
        textColor=colors.white,
        alignment=0
    )

    td_style = ParagraphStyle(
        'TD',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.5,
        leading=9.5,
        textColor=colors.HexColor("#0f172a")
    )

    td_code = ParagraphStyle(
        'TDCode',
        parent=styles['Normal'],
        fontName='Courier-Bold',
        fontSize=7.5,
        leading=9.5,
        textColor=colors.HexColor("#0284c7")
    )

    story = []

    # Document Header Title Block
    story.append(Paragraph("Vedanta.ai — System Data Dictionary", title_style))
    story.append(Paragraph("Complete PostgreSQL Database Schema & Attribute Specifications (Database: <b>plant_disease_db</b>)", subtitle_style))
    story.append(HRFlowable(width="100%", thickness=1.5, color=PRIMARY, spaceBefore=0, spaceAfter=12))

    # Overview Metadata Table
    meta_data = [
        [
            Paragraph("<b>Project:</b> Vedanta.ai Plant Disease Detection", td_style),
            Paragraph("<b>Database Engine:</b> PostgreSQL 18+", td_style),
            Paragraph("<b>Version:</b> 1.0.0", td_style)
        ],
        [
            Paragraph("<b>Target DB:</b> plant_disease_db", td_style),
            Paragraph("<b>Total Tables:</b> 12 Tables", td_style),
            Paragraph("<b>Status:</b> Production Ready", td_style)
        ]
    ]
    meta_table = Table(meta_data, colWidths=[175, 175, 173])
    meta_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#f1f5f9")),
        ('PADDING', (0, 0), (-1, -1), 6),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
    ]))
    story.append(meta_table)
    story.append(Spacer(1, 14))

    # Helper function to generate standardized Data Dictionary Tables
    def create_dictionary_table(table_name, description, columns_data):
        elements = []
        elements.append(Paragraph(f"Table: <font color='#0f5132'><u>{table_name}</u></font>", h2_style))
        elements.append(Paragraph(f"<b>Description:</b> {description}", desc_style))

        headers = ["Column Name", "Data Type", "Length", "Key", "Null", "Default", "Description & Rules"]
        table_rows = [[Paragraph(h, th_style) for h in headers]]

        for col in columns_data:
            c_name = Paragraph(f"<b>{col[0]}</b>", td_code)
            c_type = Paragraph(col[1], td_style)
            c_len = Paragraph(col[2], td_style)
            c_key = Paragraph(f"<b>{col[3]}</b>" if col[3] != '-' else '-', td_style)
            c_null = Paragraph(col[4], td_style)
            c_def = Paragraph(col[5], td_style)
            c_desc = Paragraph(col[6], td_style)
            table_rows.append([c_name, c_type, c_len, c_key, c_null, c_def, c_desc])

        # Widths total = 523pt (Matches A4 printable width with 36pt margins)
        col_widths = [110, 65, 45, 30, 28, 65, 180]
        t = Table(table_rows, colWidths=col_widths, repeatRows=1)
        
        t_style = [
            ('BACKGROUND', (0, 0), (-1, 0), HEADER_BG),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('PADDING', (0, 0), (-1, -1), 4),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ]
        
        for r_idx in range(1, len(table_rows)):
            if r_idx % 2 == 0:
                t_style.append(('BACKGROUND', (0, r_idx), (-1, r_idx), ALT_BG))
                
        t.setStyle(TableStyle(t_style))
        elements.append(t)
        elements.append(Spacer(1, 12))
        return KeepTogether(elements)

    # =========================================================================
    # SECTION 1: User & Authentication Management
    # =========================================================================
    story.append(Paragraph("1. User & Authentication Management", h1_style))
    story.append(HRFlowable(width="100%", thickness=0.8, color=colors.HexColor("#94a3b8"), spaceBefore=0, spaceAfter=8))

    auth_user_cols = [
        ("id", "INTEGER", "4 bytes", "PK", "No", "Auto-inc", "Unique identifier for user account."),
        ("username", "VARCHAR", "150", "UK", "No", "None", "Unique login identifier (mapped to user email)."),
        ("email", "VARCHAR", "254", "-", "No", "''", "User primary email address."),
        ("password", "VARCHAR", "128", "-", "No", "None", "PBKDF2 encrypted hashed password string."),
        ("first_name", "VARCHAR", "150", "-", "No", "''", "User given/first name."),
        ("last_name", "VARCHAR", "150", "-", "No", "''", "User surname/family name."),
        ("is_active", "BOOLEAN", "1 byte", "-", "No", "TRUE", "Account active flag (TRUE=Active, FALSE=Disabled)."),
        ("is_staff", "BOOLEAN", "1 byte", "-", "No", "FALSE", "Admin flag (TRUE=Admin, FALSE=Farmer)."),
        ("is_superuser", "BOOLEAN", "1 byte", "-", "No", "FALSE", "Superuser full permission flag."),
        ("date_joined", "TIMESTAMPTZ", "8 bytes", "-", "No", "CURRENT", "Account creation timestamp with timezone."),
        ("last_login", "TIMESTAMPTZ", "8 bytes", "-", "Yes", "NULL", "Timestamp of most recent login session.")
    ]
    story.append(create_dictionary_table("auth_user", "Stores user profiles and authentication accounts for Farmers and Administrators.", auth_user_cols))

    # =========================================================================
    # SECTION 2: Plant Knowledge & Treatment Catalog
    # =========================================================================
    story.append(Paragraph("2. Plant Knowledge & Treatment Catalog", h1_style))
    story.append(HRFlowable(width="100%", thickness=0.8, color=colors.HexColor("#94a3b8"), spaceBefore=0, spaceAfter=8))

    species_cols = [
        ("id", "BIGINT", "8 bytes", "PK", "No", "Auto-inc", "Unique plant species ID."),
        ("common_name", "VARCHAR", "150", "-", "No", "None", "Common plant name (e.g., Tomato, Potato)."),
        ("scientific_name", "VARCHAR", "200", "-", "Yes", "NULL", "Botanical scientific name (e.g., Solanum lycopersicum)."),
        ("category", "VARCHAR", "100", "-", "No", "'Crop'", "Category (e.g., Crop, Vegetable, Fruit, Cereal)."),
        ("description", "TEXT", "Var", "-", "Yes", "NULL", "Detailed species overview and botanical notes."),
        ("created_at", "TIMESTAMPTZ", "8 bytes", "-", "No", "CURRENT", "Entry creation timestamp.")
    ]
    story.append(create_dictionary_table("vedanta_plantspecies", "Master catalog of supported plant species.", species_cols))

    disease_cols = [
        ("id", "BIGINT", "8 bytes", "PK", "No", "Auto-inc", "Unique disease ID."),
        ("species_id", "BIGINT", "8 bytes", "FK", "No", "None", "Foreign key linking disease to plant species."),
        ("disease_name", "VARCHAR", "200", "-", "No", "None", "Disease name (e.g., Early Blight)."),
        ("scientific_name", "VARCHAR", "200", "-", "Yes", "NULL", "Pathogen scientific name (e.g., Alternaria solani)."),
        ("symptoms", "TEXT", "Var", "-", "No", "None", "Visible symptoms and infection characteristics."),
        ("created_at", "TIMESTAMPTZ", "8 bytes", "-", "No", "CURRENT", "Disease catalog entry creation timestamp.")
    ]
    story.append(create_dictionary_table("vedanta_disease", "Catalog of plant diseases, infections, and deficiencies.", disease_cols))

    treatment_cols = [
        ("id", "BIGINT", "8 bytes", "PK", "No", "Auto-inc", "Unique treatment guide ID."),
        ("disease_id", "BIGINT", "8 bytes", "FK", "No", "None", "Foreign key linking treatment to disease."),
        ("title", "VARCHAR", "200", "-", "No", "None", "Descriptive treatment title."),
        ("result_id", "BIGINT", "8 bytes", "FK/Unique", "Yes", "NULL", "Links treatment to one scan result."),
        ("response_json", "JSONB", "Var", "-", "No", "{}", "AI treatment response; primary care storage."),
    ]
    story.append(create_dictionary_table("vedanta_treatment", "Chemical, organic, and preventive treatment guides.", treatment_cols))

    # =========================================================================
    # SECTION 3: AI Detection & Diagnostics
    # =========================================================================
    story.append(Paragraph("3. AI Detection & Diagnostics", h1_style))
    story.append(HRFlowable(width="100%", thickness=0.8, color=colors.HexColor("#94a3b8"), spaceBefore=0, spaceAfter=8))

    session_cols = [
        ("id", "BIGINT", "8 bytes", "PK", "No", "Auto-inc", "Unique leaf scan session ID."),
        ("user_id", "INTEGER", "4 bytes", "FK", "Yes", "NULL", "Foreign key to owner user (NULL for guest)."),
        ("input_type", "VARCHAR", "20", "-", "No", "'Image'", "Uploaded media type: 'Image' or 'Video'."),
        ("image_path", "VARCHAR", "500", "-", "Yes", "NULL", "Server image storage path or file URL."),
        ("status", "VARCHAR", "20", "-", "No", "'Completed'", "Status: 'Pending', 'Completed', 'Failed'."),
        ("created_at", "TIMESTAMPTZ", "8 bytes", "-", "No", "CURRENT", "Scan upload timestamp.")
    ]
    story.append(create_dictionary_table("vedanta_detectionsession", "Tracks user leaf image or video detection upload sessions.", session_cols))

    aimodel_cols = [
        ("id", "BIGINT", "8 bytes", "PK", "No", "Auto-inc", "Unique AI model ID."),
        ("model_name", "VARCHAR", "150", "-", "No", "None", "Model identifier (e.g., Vedanta-Vision-ResNet)."),
        ("version", "VARCHAR", "50", "-", "No", "None", "Model release version string (e.g., 2.4.0)."),
        ("architecture", "VARCHAR", "150", "-", "No", "'ResNet50/ViT'", "Neural network backbone architecture."),
        ("accuracy_score", "DOUBLE", "8 bytes", "-", "No", "0.0", "Validation accuracy percentage (0.0 - 100.0)."),
        ("is_active", "BOOLEAN", "1 byte", "-", "No", "TRUE", "Flag indicating active production deployment."),
        ("deployed_at", "TIMESTAMPTZ", "8 bytes", "-", "No", "CURRENT", "Deployment timestamp.")
    ]
    story.append(create_dictionary_table("vedanta_aimodel", "Stores AI computer vision model versions and accuracy stats.", aimodel_cols))

    result_cols = [
        ("id", "BIGINT", "8 bytes", "PK", "No", "Auto-inc", "Unique prediction result ID."),
        ("session_id", "BIGINT", "8 bytes", "FK, UK", "No", "None", "One-to-one foreign key to detection session."),
        ("disease_id", "BIGINT", "8 bytes", "FK", "Yes", "NULL", "Foreign key to diagnosed disease (NULL if healthy)."),
        ("model_id", "BIGINT", "8 bytes", "FK", "Yes", "NULL", "Foreign key referencing AI model used."),
        ("severity", "TEXT", "Var", "-", "No", "Empty", "Severity for this individual scan."),
        ("confidence_score", "DOUBLE", "8 bytes", "-", "No", "None", "AI confidence percentage (0.0 - 100.0)."),
        ("affected_percentage", "DOUBLE", "8 bytes", "-", "No", "0.0", "Estimated percentage of leaf area infected."),
        ("detected_at", "TIMESTAMPTZ", "8 bytes", "-", "No", "CURRENT", "Inference timestamp.")
    ]
    story.append(create_dictionary_table("vedanta_detectionresult", "Stores AI model prediction, confidence, and affected leaf area.", result_cols))

    report_cols = [
        ("id", "BIGINT", "8 bytes", "PK", "No", "Auto-inc", "Unique report ID."),
        ("result_id", "BIGINT", "8 bytes", "FK, UK", "No", "None", "Foreign key to detection result."),
        ("user_id", "INTEGER", "4 bytes", "FK", "Yes", "NULL", "Foreign key referencing report owner."),
        ("generated_at", "TIMESTAMPTZ", "8 bytes", "-", "No", "CURRENT", "Report generation timestamp."),
        ("download_count", "INTEGER", "4 bytes", "-", "No", "0", "Download counter for this report.")
    ]
    story.append(create_dictionary_table("vedanta_diagnosticreport", "Generated exportable A4 PDF diagnostic reports.", report_cols))

    feedback_cols = [
        ("id", "BIGINT", "8 bytes", "PK", "No", "Auto-inc", "Unique feedback ID."),
        ("session_id", "BIGINT", "8 bytes", "FK, UK", "No", "None", "Foreign key referencing evaluated scan session."),
        ("user_id", "INTEGER", "4 bytes", "FK", "Yes", "NULL", "Foreign key referencing feedback submitter."),
        ("rating", "SMALLINT", "2 bytes", "-", "No", "5", "User rating score (1 to 5 stars)."),
        ("is_accurate", "BOOLEAN", "1 byte", "-", "No", "TRUE", "Agreement with AI diagnosis (TRUE/FALSE)."),
        ("comments", "TEXT", "Var", "-", "Yes", "NULL", "User feedback notes and expert remarks."),
        ("submitted_at", "TIMESTAMPTZ", "8 bytes", "-", "No", "CURRENT", "Feedback submission timestamp.")
    ]
    story.append(create_dictionary_table("vedanta_feedback", "User prediction accuracy feedback and star ratings.", feedback_cols))

    # =========================================================================
    # SECTION 4: Admin System Logs
    # =========================================================================
    story.append(Paragraph("4. Admin System Logs", h1_style))
    story.append(HRFlowable(width="100%", thickness=0.8, color=colors.HexColor("#94a3b8"), spaceBefore=0, spaceAfter=8))

    adminlog_cols = [
        ("id", "BIGINT", "8 bytes", "PK", "No", "Auto-inc", "Unique log entry ID."),
        ("admin_user_id", "INTEGER", "4 bytes", "FK", "No", "None", "Administrator user ID."),
        ("action_type", "VARCHAR", "150", "-", "No", "None", "Action category (e.g., User Toggle, Retrain)."),
        ("details", "TEXT", "Var", "-", "No", "None", "Detailed audit payload message."),
        ("timestamp", "TIMESTAMPTZ", "8 bytes", "-", "No", "CURRENT", "Audit log creation timestamp.")
    ]
    story.append(create_dictionary_table("vedanta_adminlog", "Audit trail logs for administrative actions.", adminlog_cols))

    # Build Document
    doc.build(story, canvasmaker=NumberedCanvas)
    print(f"[SUCCESS] Generated Data Dictionary PDF: {PDF_OUTPUT_PATH}")
    return PDF_OUTPUT_PATH


if __name__ == "__main__":
    build_pdf()
