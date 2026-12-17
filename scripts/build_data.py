"""Merges the authored complaint files, checks them, and writes the history and test splits.

Each department has 10 incidents in 5 same-kind pairs. One incident of every pair goes to the
history split (what the desk has already seen and an officer has verified) and the other to the
test split (unseen complaints used in the evaluation and as demo samples).

Run with:  python scripts/build_data.py
"""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
KEYS = {"incident_id", "department", "subtype", "ward", "urgent", "lang", "text"}

rows, problems = [], []
for part in sorted(RAW.glob("part_*.jsonl")):
    for number, line in enumerate(part.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if set(row) != KEYS or not row["text"].strip():
            problems.append(f"{part.name}:{number} bad keys or empty text")
        rows.append(row)

per_incident = Counter(row["incident_id"] for row in rows)
problems += [f"{incident} has {count} complaints" for incident, count in per_incident.items() if count != 4]
if len({row["text"] for row in rows}) != len(rows):
    problems.append("duplicate texts")
if problems:
    sys.exit("\n".join(problems))

splits = {"history": [], "test": []}
for row in rows:
    number = int(row["incident_id"].split("-")[1])
    splits["history" if number % 2 == 1 else "test"].append(row)
for name, items in splits.items():
    path = ROOT / "data" / f"complaints_{name}.jsonl"
    path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items), encoding="utf-8")
    print(name, len(items), "complaints,", len({i["incident_id"] for i in items}), "incidents,",
          dict(Counter(i["lang"] for i in items)))
