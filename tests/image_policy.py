"""Gate the actual release image against a Grype JSON report, without printing raw image metadata."""

from collections import Counter
import json
from pathlib import Path
import re
import sys


def assess(scan, image_id):
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", image_id) or scan["source"]["target"]["imageID"] != image_id:
        raise ValueError("Scan and candidate image IDs differ")
    if scan["descriptor"]["db"]["status"]["valid"] is not True:
        raise ValueError("Scanner database unavailable")
    counts = Counter()
    blockers = set()
    for match in scan["matches"]:
        finding = match["vulnerability"]
        severity = finding["severity"].lower()
        counts[severity] += 1
        if severity == "critical" or (severity == "high" and finding["fix"]["state"] == "fixed"):
            blockers.add((finding["id"], match["artifact"]["name"]))
    return counts, blockers


if __name__ == "__main__":
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    counts, blockers = assess(report, Path(sys.argv[2]).read_text(encoding="ascii").strip())
    print("Image finding counts", json.dumps(counts, sort_keys=True))
    for issue, package in sorted(blockers):
        print("Blocked", issue, package)
    if blockers:
        raise SystemExit("Resolve release-blocking image findings before retaining this build.")
