"""Remove the PDFCrowd footer and fit six source pages onto two A4 pages."""
from io import BytesIO
from pathlib import Path

from PyPDF2 import PdfReader, PdfWriter, Transformation
from PyPDF2._page import PageObject
from reportlab.pdfgen import canvas

SOURCE = Path(r"C:\Users\Harsh Parate\Downloads\pdfcrowd.pdf")
OUTPUT = Path(r"D:\vedanta.ai\pdfcrowd_2_page_A4_landscape_wireframe.pdf")

A4_WIDTH = 841.88976
A4_HEIGHT = 595.27559
MARGIN = 8.0
GAP = 4.0
PAGES_PER_SHEET = 3
FOOTER_HEIGHT = 44.0


def cover_pdfcrowd_footer(page):
    """Cover the promotional footer and remove link annotations in its area."""
    page_width = float(page.mediabox.width)
    packet = BytesIO()
    mask = canvas.Canvas(packet, pagesize=(page_width, float(page.mediabox.height)))
    mask.setFillColorRGB(1, 1, 1)
    mask.rect(0, 0, page_width, FOOTER_HEIGHT, fill=1, stroke=0)
    mask.save()
    packet.seek(0)
    page.merge_page(PdfReader(packet).pages[0])

    annotations = page.get("/Annots")
    if annotations:
        kept = []
        for annotation_ref in annotations:
            annotation = annotation_ref.get_object()
            rect = annotation.get("/Rect")
            if not rect or float(rect[1]) >= FOOTER_HEIGHT:
                kept.append(annotation_ref)
        if kept:
            page["/Annots"] = type(annotations)(kept)
        else:
            del page["/Annots"]


def build_pdf():
    reader = PdfReader(str(SOURCE))
    writer = PdfWriter()
    slot_width = (A4_WIDTH - 2 * MARGIN - (PAGES_PER_SHEET - 1) * GAP) / PAGES_PER_SHEET
    usable_height = A4_HEIGHT - 2 * MARGIN

    for sheet_start in range(0, len(reader.pages), PAGES_PER_SHEET):
        sheet = PageObject.create_blank_page(width=A4_WIDTH, height=A4_HEIGHT)

        for slot_index, source_index in enumerate(
            range(sheet_start, min(sheet_start + PAGES_PER_SHEET, len(reader.pages)))
        ):
            source = reader.pages[source_index]
            cover_pdfcrowd_footer(source)

            source_width = float(source.mediabox.width)
            source_height = float(source.mediabox.height) - FOOTER_HEIGHT
            source.cropbox.lower_left = (0, FOOTER_HEIGHT)

            scale = min(slot_width / source_width, usable_height / source_height)
            rendered_width = source_width * scale
            rendered_height = source_height * scale
            slot_left = MARGIN + slot_index * (slot_width + GAP)
            x = slot_left + (slot_width - rendered_width) / 2
            y = MARGIN + (usable_height - rendered_height) / 2

            source.add_transformation(
                Transformation()
                .translate(0, -FOOTER_HEIGHT)
                .scale(scale, scale)
                .translate(x, y)
            )
            sheet.merge_page(source)

        writer.add_page(sheet)

    with OUTPUT.open("wb") as output_file:
        writer.write(output_file)
    return OUTPUT


if __name__ == "__main__":
    print(build_pdf())


