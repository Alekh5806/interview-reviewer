
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from pypdf import PdfReader
from docx import Document

from ..config import (
    ALLOWED_RESUME_EXTENSIONS,
    MAX_RESUME_SIZE_BYTES
)


# ==========================================
# CUSTOM RESUME PARSING ERROR
# ==========================================

MAX_PAGES = 15
MAX_TEXT = 60_000
MAX_ENTRIES = 500
MAX_EXPANDED = 20 * 1024 * 1024


class ResumeParsingError(Exception):
    """Raised when a resume cannot be processed."""

    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.status_code = status_code


# ==========================================
# PDF TEXT EXTRACTION
# ==========================================

class TextParts(list):
    def __init__(self):
        super().__init__()
        self.size = 0

    def append(self, value):
        self.size += len(value) + 2
        if self.size > MAX_TEXT:
            raise ResumeParsingError("Resume text exceeds the extraction limit.", 413)
        super().append(value)


def validate_package(stream):
    try:
        with ZipFile(stream) as archive:
            items = archive.infolist()
            names = set(archive.namelist())
            if len(items) > MAX_ENTRIES or sum(i.file_size for i in items) > MAX_EXPANDED:
                raise ResumeParsingError("DOCX exceeds the expansion limit.", 413)
            if (not {"[Content_Types].xml", "_rels/.rels", "word/document.xml"} <= names
                    or len(names) != len(items) or any(i.flag_bits & 1 for i in items)
                    or any(name.lower().endswith("vbaproject.bin") for name in names)):
                raise ResumeParsingError("Unsupported DOCX package.")
    except BadZipFile as exc:
        raise ResumeParsingError("The DOCX file is damaged or could not be read.") from exc
    finally:
        stream.seek(0)


def extract_pdf_text(file_stream):
    """
    Extracts readable text from a PDF file.

    Args:
        file_stream: Uploaded PDF file stream.

    Returns:
        str: Extracted PDF text.
    """

    try:
        reader = PdfReader(file_stream, strict=False)

        # Reject password-protected PDFs
        if reader.is_encrypted:
            raise ResumeParsingError(
                "Password-protected PDF files are not supported."
            )

        if len(reader.pages) > MAX_PAGES:
            raise ResumeParsingError("PDF must contain at most 15 pages.", 413)
        extracted_pages = TextParts()

        for page in reader.pages:

            page_text = page.extract_text() or ""

            if page_text.strip():
                extracted_pages.append(page_text.strip())

        return "\n\n".join(extracted_pages)

    except ResumeParsingError:
        raise

    except Exception as exc:
        raise ResumeParsingError(
            "The PDF file is damaged or could not be read."
        ) from exc


# ==========================================
# DOCX TEXT EXTRACTION
# ==========================================

def extract_docx_text(file_stream):
    """
    Extracts readable text from a DOCX document.

    Includes:
    1. Paragraphs
    2. Tables
    3. Header text
    4. Footer text

    Args:
        file_stream: Uploaded DOCX file stream.

    Returns:
        str: Extracted DOCX text.
    """

    try:
        validate_package(file_stream)
        document = Document(file_stream)

        extracted_parts = TextParts()

        # Read paragraphs and tables once, in document order.
        for block in document.iter_inner_content():

            # Handle normal paragraphs
            if hasattr(block, "text"):

                text = block.text.strip()

                if text:
                    extracted_parts.append(text)

            # Handle tables
            else:

                for row in block.rows:

                    row_values = []

                    for cell in row.cells:

                        cell_text = cell.text.strip()

                        if cell_text:
                            row_values.append(cell_text)

                    if row_values:
                        extracted_parts.append(
                            " | ".join(row_values)
                        )

        # Extract header and footer content
        for section in document.sections:

            for paragraph in section.header.paragraphs:

                text = paragraph.text.strip()

                if text:
                    extracted_parts.append(text)

            for paragraph in section.footer.paragraphs:

                text = paragraph.text.strip()

                if text:
                    extracted_parts.append(text)

        return "\n\n".join(extracted_parts)

    except ResumeParsingError:
        raise

    except Exception as exc:
        raise ResumeParsingError(
            "The DOCX file is damaged or could not be read."
        ) from exc


# ==========================================
# MAIN RESUME EXTRACTION FUNCTION
# ==========================================

def extract_resume_text(uploaded_file):
    """
    Identifies the uploaded resume type and extracts text.

    Supported formats:
        PDF
        DOCX

    Args:
        uploaded_file: Flask uploaded FileStorage object.

    Returns:
        str: Extracted and normalized resume text.

    Raises:
        ResumeParsingError: If the file cannot be processed.
    """

    # Step 1: Validate uploaded file
    if uploaded_file is None:
        raise ResumeParsingError(
            "No resume file was provided."
        )

    # Step 2: Validate filename
    filename = (uploaded_file.filename or "").strip()

    if not filename:
        raise ResumeParsingError(
            "The uploaded file must have a filename."
        )

    # Step 3: Identify file extension
    extension = Path(filename).suffix.lower()

    if extension not in ALLOWED_RESUME_EXTENSIONS:
        raise ResumeParsingError(
            "Only PDF and DOCX resume files are supported."
        )

    file_stream = uploaded_file.stream

    # Check actual uploaded file size
    try:
        file_stream.seek(0, 2)
        file_size = file_stream.tell()
        file_stream.seek(0)

    except Exception as exc:
        raise ResumeParsingError(
            "Unable to determine uploaded file size."
        ) from exc

    if file_size > MAX_RESUME_SIZE_BYTES:
        raise ResumeParsingError(
            "Resume file must not exceed 5 MB.",
            status_code=413
        )

    try:
        # Step 4: Inspect file signature
        file_stream.seek(0)

        file_signature = file_stream.read(8)

        file_stream.seek(0)

        # Step 5: Validate actual file type
        if extension == ".pdf":

            if not file_signature.startswith(b"%PDF-"):
                raise ResumeParsingError(
                    "The uploaded file is not a valid PDF."
                )

            extracted_text = extract_pdf_text(file_stream)

        elif extension == ".docx":

            if file_signature[:2] != b"PK":
                raise ResumeParsingError(
                    "The uploaded file is not a valid DOCX."
                )

            extracted_text = extract_docx_text(file_stream)

        else:
            raise ResumeParsingError(
                "Unsupported resume format."
            )

    except ResumeParsingError:
        raise

    except Exception as exc:
        raise ResumeParsingError(
            "Unable to process the uploaded resume."
        ) from exc

    finally:
        # Reset stream position for any later processing
        try:
            file_stream.seek(0)
        except Exception:
            pass

    # Step 6: Normalize extracted text
    normalized_text = "\n".join(
        line.strip()
        for line in extracted_text.splitlines()
        if line.strip()
    )

    # Step 7: Reject empty or unreadable resumes
    if not normalized_text:
        raise ResumeParsingError(
            "No readable text was found in the resume. "
            "Scanned or image-only PDFs are not supported yet."
        )

    return normalized_text
