"""Freeze a validated ten-item set and a private scoring rubric per question."""
from collections import Counter
from functools import lru_cache
import json
import random
import re

from ..config import BACKEND_DIR

POINTS = {"easy": 5, "medium": 10, "hard": 15}
MIX = {"theory": 6, "code": 4}
VERSION = "practice-v1"
TOPICS = {"python": "Python", "Java": "Java", "DBMS": "SQL", "DS": "Data structures"}
ALIASES = {
    "python": "python", "python3": "python", "python 3": "python", "java": "Java",
    "sql": "DBMS", "dbms": "DBMS", "postgresql": "DBMS", "mysql": "DBMS", "databases": "DBMS",
    "data structures": "DS", "ds": "DS", "dsa": "DS", "algorithms": "DS",
}

# Only reviewed short-response items are automatically scored. Each entry maps
# a subject-local ID to accepted alternatives and an optional prompt correction.
REVIEWED = {
    "python": {
        2: ("def",), 6: ("pop()|pop|list.pop()", "Which list method removes and returns the last item by default?"),
        8: ("self", "What is the conventional name for the first parameter of a Python instance method?"),
        9: ("len|len()", "Which built-in function returns a list's item count?"),
        11: ("tuple", "Which built-in type represents an immutable sequence created with (1, 2)?"),
        13: ("module", "What do you call a Python file imported as a unit of code?"),
        15: ("except", "Which keyword begins an exception handler after try?"),
        16: ("yield", "Which keyword produces a value while suspending a Python generator function?"),
        18: ("PEP 8|PEP8", "Which numbered PEP is the Python style guide?"),
        1: (), 3: (), 5: (), 7: (), 10: (), 12: (), 14: (), 65: (),
    },
    "Java": {
        1: ("JVM|Java Virtual Machine", "What virtual machine executes Java bytecode?"),
        2: ("char", "Which Java primitive represents one UTF-16 code unit?"),
        4: ("method overriding|overriding",), 5: ("private",), 7: ("throw",),
        8: ("no", "Can a Java class directly extend two classes? Answer yes or no."),
        11: ("HashMap", "Which Java Map class is the direct superclass of LinkedHashMap?"),
        12: ("false",), 13: ("Runnable", "Which functional interface with a void run() method can you pass to Thread?"),
        3: (), 6: ("ArrayIndexOutOfBoundsException|java.lang.ArrayIndexOutOfBoundsException",
                   "Name the exception thrown by int[] a = {1,2}; System.out.println(a[2]);"),
        10: ("false",), 14: (), 18: (), 22: (), 25: (), 42: (),
    },
    "DS": {
        1: ("stack|a stack",), 2: ("O(1)|constant|constant time",), 5: ("queue|a queue",),
        6: ("2|two",), 10: ("left|left subtree|the left subtree",),
        11: ("O(n)|linear|linear time",), 13: ("preorder|pre-order|pre order",),
        3: ("2", "Start with an empty stack. Push 1, then push 2. What does pop() return?"),
        7: ("2*i+1|2i+1|i*2+1|1+2*i|1+2i",
                   "In a zero-based binary heap, give the left child index of i as a formula."),
        12: ("5", "In Java, int[] a = {10, 20}; int[] b = a; b[0] = 5; System.out.print(a[0]); What prints?"),
        17: ("20", "An empty FIFO queue receives 10, removes its head, then receives 20. What does peek() return?"),
        20: ("1", "In Python, L = [1, 2, 3]; L.insert(0, 4); print(L[1]). What prints?"),
        24: ("1", "A circular queue uses three slots. If the tail is at index 0, what is (tail + 1) % 3?"), 27: (),
    },
    "DBMS": {
        1: ("primary key", "Which designated table constraint uniquely identifies each row and disallows nulls?"),
        3: ("atomicity consistency isolation durability", "Expand ACID in order, separating words with commas."),
        4: ("truncate|truncate table", "Which SQL command empties a table without DELETE or dropping the table?"),
        6: ("normalization|normalisation", "What process organizes relations to reduce redundancy and update anomalies?"),
        7: ("foreign key", "Which constraint enforces referential integrity between tables?"),
        8: ("where", "Which SQL clause filters rows before grouping?"),
        10: ("commit", "Which SQL statement makes a transaction's changes permanent?"),
        11: ("atomicity", "Which ACID property requires a transaction to succeed or fail as a unit?"),
        13: ("candidate key", "What is a minimal superkey called?"),
        14: ("alter table|alter", "Which SQL command changes an existing table definition?"),
        2: ("3", "Employees contains three rows. How many rows does SELECT * FROM Employees return?"),
        5: ("4", "Orders has four rows, one with a null price. What does SELECT COUNT(*) FROM Orders return?"),
        9: ("2", "Customers has cities A, A, B. How many rows does SELECT DISTINCT City FROM Customers return?"),
        12: ("3", "Student has CourseID values 1, 1, 2, 3. Course has 1, 2. How many rows does an inner join on CourseID return?"),
        15: ("2", "Names are Amy, Abe, Ben. How many rows match WHERE Name LIKE 'A%'?"),
        18: ("1|one", "How many columns are added by ALTER TABLE Users ADD Email VARCHAR(255)?"),
    },
}


def text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or "\0" in value:
        raise ValueError("Invalid question field")
    value.encode("utf-8")
    return value.strip()


def normalize(prompt):
    return re.sub(r"\s+", " ", prompt.casefold()).strip(" ?.!")


@lru_cache(maxsize=1)
def catalog():
    catalog = {}
    for subject, rules in REVIEWED.items():
        data = json.loads((BACKEND_DIR / "questions" / (subject + ".json")).read_text(encoding="utf-8"))
        by_id = {row["id"]: row for row in data}
        if len(by_id) != len(data):
            raise ValueError("Duplicate IDs in " + subject)
        items = []
        for number, rule in rules.items():
            row = by_id[number]
            prompt = rule[1] if len(rule) == 2 else row["question"]
            alternatives = rule[0].split("|") if rule else [row["answer"]]
            if alternatives == [""]:
                if (subject, number) != ("python", 65):
                    raise ValueError("Missing reference")
                alternatives = ["''", '""', "empty string", "blank line"]
                prompt += " Write '' for an empty string."
            kind = row["type"]
            answer = "" if (subject, number) == ("python", 65) else alternatives[0]
            rubric = dict(version=VERSION, bankId=f"{subject}:{number}", topic=TOPICS[subject],
                          difficulty=row["difficulty"], maximum=POINTS[row["difficulty"]],
                          mode="exact", accepted=alternatives,
                          caseSensitive=kind == "code" and subject in ("python", "Java"),
                          criteria=["Supply the requested term, value or output."])
            items.append(dict(question=prompt, answer=answer, type=kind, rubric=rubric))
        catalog[subject] = items
    return catalog


def validate_set(items):
    if len(items) != 10 or Counter(i["type"] for i in items) != MIX:
        raise ValueError("Invalid mix")
    prompts = {normalize(text(i["question"], 2000)) for i in items}
    if "" in prompts or len(prompts) != 10:
        raise ValueError("Duplicate prompts")
    return items


def local_set(skills):
    subjects = list(dict.fromkeys(ALIASES[s.casefold()] for s in skills if s.casefold() in ALIASES))
    source = "bank" if subjects else "general"
    subjects = subjects or list(TOPICS)
    rng = random.SystemRandom()
    selected = []
    for kind, count in MIX.items():
        rng.shuffle(subjects)
        pools = [[item for item in catalog()[s] if item["type"] == kind] for s in subjects]
        for pool in pools:
            rng.shuffle(pool)
        for i in range(count):
            selected.append(pools[i % len(pools)].pop())
    rng.shuffle(selected)
    return validate_set(selected), source


def generated_set(raw, skills):
    if not isinstance(raw, list) or len(raw) != 10:
        raise ValueError("Invalid model response")
    topics = {s.casefold(): s for s in skills}
    items = []
    for row in raw:
        if not isinstance(row, dict):
            raise ValueError("Invalid question")
        kind = row.get("type")
        level = row.get("difficulty")
        topic = topics.get(text(row.get("topic"), 80).casefold())
        criteria = row.get("criteria")
        if (kind not in ("code", "theory") or level not in tuple(POINTS) or not topic
                or not isinstance(criteria, list) or not 2 <= len(criteria) <= 4):
            raise ValueError("Invalid rubric")
        criteria = [text(c, 240) for c in criteria]
        unique = set(map(normalize, criteria))
        if "" in unique or len(unique) != len(criteria):
            raise ValueError("Repeated criteria")
        rubric = dict(version=VERSION, mode="open", topic=topic, difficulty=level,
                      maximum=POINTS[level], criteria=criteria)
        items.append(dict(question=text(row.get("question"), 1200), answer=text(row.get("answer"), 1600),
                          type=kind, rubric=rubric))
    return validate_set(items)
