
from io import BytesIO
from resume_test_data import sample_stream
from unittest.mock import patch

from backend.app import app, interviewer
from backend.config import MAX_RESUME_SIZE_BYTES


# ==========================================
# RESUME API TEST
# ==========================================

app.config["TESTING"] = True

client = app.test_client()

MOCK_RESULT = {
    "skills": ["Python", "Flask", "JavaScript"],
    "experience_level": None
}


# ==========================================
# TEST 1: MISSING RESUME
# ==========================================

print("\nTest 1: Missing resume file")

response = client.post(
    "/api/parse-resume",
    data={},
    content_type="multipart/form-data"
)

print("Status:", response.status_code)
print("Response:", response.get_json())
assert response.status_code == 400


# ==========================================
# TEST 2: UNSUPPORTED FILE
# ==========================================

print("\nTest 2: Unsupported file")

response = client.post(
    "/api/parse-resume",
    data={
        "resume": (
            BytesIO(b"Sample text"),
            "resume.txt"
        )
    },
    content_type="multipart/form-data"
)

print("Status:", response.status_code)
print("Response:", response.get_json())
assert response.status_code == 400


# ==========================================
# TEST 3: FAKE PDF
# ==========================================

print("\nTest 3: Invalid PDF")

response = client.post(
    "/api/parse-resume",
    data={
        "resume": (
            BytesIO(b"Not a real PDF"),
            "fake.pdf"
        )
    },
    content_type="multipart/form-data"
)

print("Status:", response.status_code)
print("Response:", response.get_json())
assert response.status_code == 400


# ==========================================
# TEST 4: OVERSIZED RESUME
# ==========================================

print("\nTest 4: Oversized resume")

large_content = (
    b"%PDF-" +
    b"A" * MAX_RESUME_SIZE_BYTES
)

response = client.post(
    "/api/parse-resume",
    data={
        "resume": (
            BytesIO(large_content),
            "large.pdf"
        )
    },
    content_type="multipart/form-data"
)

print("Status:", response.status_code)
print("Response:", response.get_json())
assert response.status_code == 413


# ==========================================
# TEST 5 AND 6: VALID PDF AND DOCX
# ==========================================

with patch.object(
    interviewer,
    "parse_resume",
    return_value=MOCK_RESULT
) as mock_ai:

    for filename in [
        "sample_resume.pdf",
        "sample_resume.docx"
    ]:

        print(f"\nTesting valid resume: {filename}")

        with sample_stream(filename) as file_stream:

            response = client.post(
                "/api/parse-resume",
                data={
                    "resume": (
                        file_stream,
                        filename
                    )
                },
                content_type="multipart/form-data"
            )

        print("Status:", response.status_code)
        print("Response:", response.get_json())

        assert response.status_code == 200
        assert response.get_json()["success"] is True
        assert "skills" in response.get_json()["data"]

    assert mock_ai.call_count == 2

print("\nAll resume API tests completed.")
