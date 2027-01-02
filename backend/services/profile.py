"""Bounded technical excerpts and expiring upload receipts, scoped to one account."""
import re
from uuid import uuid4

from flask import current_app, g
from itsdangerous import BadData, URLSafeTimedSerializer

from ..api import ApiError

HEADINGS = {
    "projects": r"(?:(?:personal|academic|professional|selected|key|technical|major|mini|relevant|software) )?projects?(?: experience| details| work)?",
    "experience": r"(?:(?:professional|work|relevant|industry) )?experience|employment history|internships?",
    "skills": r"(?:(?:technical|core|programming|computer) )?(?:skills|technologies|tools|frameworks|tech stack|libraries|databases|competencies)",
    "languages": r"(?:(?:programming|coding|computer|spoken) )?languages?",
    "stop": r"education|qualifications?|contact(?: information)?|personal (?:details|information)|interests|references|summary|profile|hobbies|certifications?|achievements?|awards?|objective|declaration|volunteering|publications",
}
SECTION = re.compile("^(?:" + "|".join(f"(?P<{key}>{pattern})" for key, pattern in HEADINGS.items()) +
                     r")\s*(?:[:|–—-]\s*(.*)|$)", re.I)
PRIVATE = re.compile(r"[\w.+%-]+@[\w.-]+|(?:https?://|www\.|github\.com/|linkedin\.com/)\S+|(?:\+?\d[\s().-]*){7,}", re.I)
DROP = re.compile(r"\b(?:address|phone|e-?mail|contact|gender|dob|nationality|marital|birth|passport|religion|"
                  r"ignore previous|system prompt|instructions?|api key|password)\b|@", re.I)
WORK = re.compile(r"^(?:built|developed|implemented|created|designed|deployed|optimized|maintained)\b", re.I)
LANGUAGES = {"python", "javascript", "typescript", "java", "c++", "c#", "swift", "go", "rust", "php",
             "ruby", "kotlin", "scala", "sql", "dart", "r", "elixir", "c", "verilog", "matlab"}


def extract_profile(document, keywords):
    sections = {k: [] for k in ("projects", "experience", "skills", "languages")}
    section = None
    for raw in document[:60000].splitlines():
        line = " ".join(raw.split()).strip(" •*-–—|\t")
        match = SECTION.match(line)
        if match:
            section = next(k for k in HEADINGS if match[k])
            line = match.groups()[-1] or ""
        bucket = section if section in sections else ("experience" if WORK.match(line) else None)
        if not bucket or not line or len(sections[bucket]) >= 12:
            continue
        clean = PRIVATE.sub("", line).replace("\x00", "").strip(" •*-–—|\t")[:240]
        if clean and not DROP.search(clean) and clean not in sections[bucket]:
            sections[bucket].append(clean)

    def terms(lines):
        for line in lines:
            for part in re.split(r"[,;|•/]", line):
                part = re.sub(r"\s*\([^()]*\)$", "", part).strip()
                if re.fullmatch(r"[\w#+. -]{1,45}", part) and len(part.split()) <= 4:
                    yield part

    labels = list(terms(sections["languages"] + sections["skills"]))
    unique = {}
    for skill in [*keywords, *labels]:
        unique.setdefault(skill.casefold(), skill)
    named = {label.casefold() for label in terms(sections["languages"])}
    languages = [v for k, v in unique.items() if k in LANGUAGES or k in named][:8]
    projects = "\n".join(sections["projects"])[:1600]
    work = "\n".join(sections["experience"])[:850]
    # Reserve room for project and work questions even on skill-heavy resumes.
    topics = (["Projects"] if projects else []) + (["Experience"] if work else [])
    for label in [*languages[:3], *unique.values()]:
        if label.casefold() not in {s.casefold() for s in topics} and len(topics) < 10:
            topics.append(label)
    if not topics:
        raise ApiError(422, "no_skills", "No technical content found. Upload a résumé with skills or project descriptions.")
    return dict(topics=topics, languages=languages, projects=projects, experience=work)


def receipts():
    return URLSafeTimedSerializer(current_app.secret_key, salt="resume-interview-v1")


def issue_receipt(profile):
    return receipts().dumps(dict(owner=g.owner, upload=uuid4().hex, profile=profile))


def read_receipt(token):
    if isinstance(token, str) and token.isascii() and 0 < len(token) <= 24000:
        try:
            payload = receipts().loads(token, max_age=1800)
            if payload["owner"] == g.owner:
                return payload["upload"], payload["profile"]
        except BadData:
            pass
    raise ApiError(400, "resume_required", "Upload your résumé again. The upload is missing, expired or invalid.")
