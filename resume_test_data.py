"""Generate synthetic resumes in memory for the manual tests."""

from io import BytesIO

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def sample_stream(filename):
    stream = BytesIO()
    if filename.endswith(".docx"):
        from docx import Document

        doc = Document()
        doc.add_paragraph("Interview Reviewer")
        doc.add_table(rows=1, cols=1).cell(0, 0).text = "Python and Flask"
        doc.save(stream)
    elif filename.endswith(".pdf"):
        writer = PdfWriter()
        page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})
        })
        content = DecodedStreamObject()
        content.set_data(
            b"BT /F1 12 Tf 72 720 Td (Interview Reviewer - Python and Flask) Tj ET"
        )
        page.replace_contents(content)
        writer.write(stream)
    else:
        raise ValueError("Expected a PDF or DOCX sample")
    stream.seek(0)
    return stream
