
from resume_test_data import sample_stream

from werkzeug.datastructures import FileStorage

from backend.services.resume_parser import (
    extract_resume_text
)


# ==========================================
# RESUME PARSER MANUAL TEST
# ==========================================

TEST_FILES = [
    "sample_resume.pdf",
    "sample_resume.docx"
]

for filename in TEST_FILES:

    with sample_stream(filename) as file_stream:
        uploaded_file = FileStorage(stream=file_stream, filename=filename)
        extracted_text = extract_resume_text(uploaded_file)

    for label in ("Python", "Flask", "Interview Reviewer"):
        assert extracted_text.count(label) == 1, f"{filename}: missing or repeated {label}"
    print("RESULT: PASSED")
