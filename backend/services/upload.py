"""Run each untrusted document in a short-lived process without application secrets."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from threading import BoundedSemaphore

import psutil
from werkzeug.datastructures import FileStorage

from ..config import ALLOWED_RESUME_EXTENSIONS, MAX_RESUME_SIZE_BYTES, PROJECT_ROOT
from .resume_parser import ResumeParsingError, extract_resume_text

MAX_SECONDS = 10
MAX_RSS = 256 * 1024 * 1024
SLOTS = BoundedSemaphore(2)


def extract_isolated(upload):
    suffix = Path((upload.filename or "").strip()).suffix.lower()
    if suffix not in ALLOWED_RESUME_EXTENSIONS:
        raise ResumeParsingError("Only PDF and DOCX resume files are supported.")
    data = upload.stream.read(MAX_RESUME_SIZE_BYTES + 1)
    if not data:
        raise ResumeParsingError("The resume is empty.")
    if len(data) > MAX_RESUME_SIZE_BYTES:
        raise ResumeParsingError("Resume file must not exceed 5 MB.", 413)
    if not SLOTS.acquire(blocking=False):
        raise ResumeParsingError("Resume processing is busy. Please retry.", 503)
    try:
        return run_worker(data, suffix)
    finally:
        SLOTS.release()


def run_worker(data, suffix):
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "TEMP", "TMP", "WINDIR") if k in os.environ}
    with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as result:
        source.write(data)
        source.seek(0)
        with subprocess.Popen(
            [sys.executable, "-B", "-m", "backend.services.upload", suffix],
            cwd=PROJECT_ROOT, env=env, stdin=source, stdout=result, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as child:
            try:
                deadline = time.monotonic() + MAX_SECONDS
                worker = psutil.Process(child.pid)
                while child.poll() is None:
                    if time.monotonic() >= deadline or worker.memory_info().rss > MAX_RSS:
                        raise ResumeParsingError("Resume exceeds processing limits.", 413)
                    time.sleep(0.025)
            except psutil.NoSuchProcess:
                child.wait(timeout=1)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
            if child.returncode:
                raise ResumeParsingError("The document could not be processed.")
        result.seek(0)
        output = json.load(result)
        if "error" in output:
            raise ResumeParsingError(output["error"], output["status"])
        return output["text"]


def main():
    if sys.platform.startswith("linux"):
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (MAX_RSS, MAX_RSS))
        resource.setrlimit(resource.RLIMIT_CPU, (MAX_SECONDS, MAX_SECONDS))
    stream = io.BytesIO(sys.stdin.buffer.read(MAX_RESUME_SIZE_BYTES + 1))
    try:
        text = extract_resume_text(FileStorage(stream=stream, filename="resume" + sys.argv[1]))
        print(json.dumps({"text": text}))
    except ResumeParsingError as error:
        print(json.dumps({"error": str(error), "status": error.status_code}))


if __name__ == "__main__":
    main()
