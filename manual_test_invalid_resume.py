
from io import BytesIO

from werkzeug.datastructures import FileStorage

from backend.services.resume_parser import (
    extract_resume_text,
    ResumeParsingError
)


def test_invalid_resume(filename, content, expected_message):
    """
    Verifies that invalid resume files are rejected correctly.
    """

    uploaded_file = FileStorage(
        stream=BytesIO(content),
        filename=filename
    )

    try:
        extract_resume_text(uploaded_file)

        print(f"FAILED: {filename} was accepted unexpectedly.")

    except ResumeParsingError as exc:

        if str(exc) == expected_message:
            print(f"PASSED: {filename}")
            print(f"Reason: {exc}")

        else:
            print(f"FAILED: Unexpected error for {filename}")
            print(f"Expected: {expected_message}")
            print(f"Actual: {exc}")


# ==========================================
# TEST 1: FAKE PDF FILE
# ==========================================

print("\nTest 1: Invalid PDF content")

test_invalid_resume(
    filename="fake.pdf",
    content=b"Not a real PDF",
    expected_message="The uploaded file is not a valid PDF."
)


# ==========================================
# TEST 2: UNSUPPORTED FILE EXTENSION
# ==========================================

print("\nTest 2: Unsupported file extension")

test_invalid_resume(
    filename="resume.txt",
    content=b"Sample text",
    expected_message="Only PDF and DOCX resume files are supported."
)


# ==========================================
# TEST 3: CORRUPTED DOCX FILE
# ==========================================

print("\nTest 3: Corrupted DOCX file")

test_invalid_resume(
    filename="broken.docx",
    content=b"PK\x03\x04not a valid DOCX document",
    expected_message="The DOCX file is damaged or could not be read."
)
