"""Practice rubric v1. The server assigns points, never the model or browser."""
import re
from decimal import Decimal, ROUND_HALF_UP

from .agent import ProviderError
from .services.questions import VERSION, text


def normalize(value, rubric):
    value = value.strip()
    if rubric["caseSensitive"]:
        return value
    if rubric["bankId"] == "DS:7":
        return re.sub(r"\s+", "", value)
    return " ".join(value.casefold().replace(",", " ").split()).rstrip(".")


def evaluate(agent, question, reference, rubric, answer):
    if not answer or not answer.strip() or not rubric or rubric.get("version") != VERSION:
        raise ProviderError("ungradable")
    criteria = rubric["criteria"]
    maximum = rubric["maximum"]
    if rubric["mode"] == "exact":
        accepted = {normalize(item, rubric) for item in rubric["accepted"]}
        correct = normalize(answer, rubric) in accepted
        checks = [{"met": correct, "quote": answer.strip()[:240] if correct else ""}]
        step = ("Explain how you reached this answer without looking at the reference." if correct else
                "Compare your response with the reference and retry using only the requested term or output.")
        model = "local-exact-v1"
    elif rubric["mode"] == "open":
        raw = agent.grade(question, reference, criteria, answer)
        try:
            if not isinstance(raw, dict) or set(raw) != {"checks", "nextStep"}:
                raise ValueError
            checks = raw["checks"]
            if not isinstance(checks, list) or len(checks) != len(criteria):
                raise ValueError
            for check in checks:
                if not isinstance(check, dict) or set(check) != {"met", "quote"} or type(check["met"]) is not bool:
                    raise ValueError
                if check["met"]:
                    text(check["quote"], 240)
                    if check["quote"] not in answer:
                        raise ValueError
                elif check["quote"] != "":
                    raise ValueError
            step = text(raw["nextStep"], 300)
        except ValueError:
            raise ProviderError("invalid_grade") from None
        model = agent.model
    else:
        raise ProviderError("ungradable")

    earned = Decimal(maximum) * sum(c["met"] for c in checks) / len(criteria)
    return dict(points=float(earned.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                checks=checks, nextStep=step, model=model, rubricVersion=VERSION)


def build_report(rows):
    answers = []
    earned = Decimal(0)
    maximum = skipped = pending = failed = 0
    for prompt, reference, action, answer, status, rubric, result, error, tries in rows:
        if rubric:
            maximum += rubric["maximum"]
        item = dict(question=prompt, expected_answer=reference, action=action, user_answer=answer,
                    maximum=rubric["maximum"] if rubric else None,
                    topic=rubric["topic"] if rubric else None, points=None, grading=status)
        if action == "skip":
            skipped += 1
            item.update(points=0, grading="skipped")
        elif not rubric or status == "failed":
            failed += 1
            item.update(grading="failed", error=error or "legacy",
                        retryable=bool(rubric and tries < 3 and error not in ("legacy", "ungradable")))
        elif status == "complete" and result:
            earned += Decimal(str(result["points"]))
            missing = [c for c, check in zip(rubric["criteria"], result["checks"], strict=True) if not check["met"]]
            item.update(**result, missing=missing, criteria=rubric["criteria"],
                        evidence=[c["quote"] for c in result["checks"] if c["met"]])
        else:
            pending += 1
        answers.append(item)
    score = None
    if maximum and not pending and not failed and all(item["maximum"] for item in answers):
        score = int((100 * earned / maximum).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return dict(answers=answers, score=score, earned=float(earned), maximum=maximum,
                answered=len(rows) - skipped, skipped=skipped, pending=pending, failed=failed,
                retryable=any(a.get("retryable") for a in answers))
