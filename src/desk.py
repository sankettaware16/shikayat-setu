"""The grievance desk: stores complaints, routes new ones and groups repeats into issues."""
import json
import sqlite3
import threading
import unicodedata
from datetime import datetime, timezone

import numpy as np

from . import config, routing

WARDS = ["Gandhi Nagar", "Shivaji Chowk", "Nehru Colony", "Station Road", "Ambedkar Nagar", "Rajiv Colony",
         "Subhash Market", "Tilak Road", "Azad Maidan", "Indira Nagar", "Patel Chowk", "Shastri Nagar"]

SCRIPTS = {"DEVANAGARI": "Devanagari", "BENGALI": "Bengali-Assamese", "GURMUKHI": "Gurmukhi",
           "GUJARATI": "Gujarati", "ORIYA": "Odia", "TAMIL": "Tamil", "TELUGU": "Telugu",
           "KANNADA": "Kannada", "MALAYALAM": "Malayalam", "ARABIC": "Perso-Arabic", "LATIN": "Latin",
           "MEETEI": "Meetei Mayek", "OL": "Ol Chiki"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS complaints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    ward TEXT,
    script TEXT,
    created_at TEXT,
    department TEXT,
    verified INTEGER DEFAULT 0,     -- an officer has confirmed the department
    match_score REAL,
    margin REAL,
    needs_review INTEGER DEFAULT 0,
    urgent INTEGER DEFAULT 0,
    urgent_score REAL,
    issue_id INTEGER,
    duplicate_similarity REAL,
    status TEXT DEFAULT 'open',
    vec BLOB                        -- incident vector, used to spot repeats
);
CREATE TABLE IF NOT EXISTS catalogue_extra (department TEXT, text TEXT);
"""


def detect_script(text):
    """Names the writing system of the text from its Unicode characters. Not a model."""
    counts = {}
    for char in text:
        if char.isalpha():
            word = unicodedata.name(char, "").split(" ")[0]
            if word in SCRIPTS:
                counts[word] = counts.get(word, 0) + 1
    return SCRIPTS[max(counts, key=counts.get)] if counts else "Unknown"


def load_departments():
    return json.loads((config.DATA_DIR / "departments.json").read_text(encoding="utf-8"))


def load_catalogue():
    """The problem catalogue: short lines describing what each department handles."""
    catalogue = json.loads((config.DATA_DIR / "problem_catalogue.json").read_text(encoding="utf-8"))
    return [(department, line) for department, lines in catalogue.items() for line in lines]


def load_urgent_signals():
    return json.loads((config.DATA_DIR / "urgent_signals.json").read_text(encoding="utf-8"))


class Desk:
    def __init__(self, embedder, db_path=config.DB_PATH):
        self.embedder = embedder
        self.lock = threading.RLock()
        self.departments = load_departments()
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.signals = load_urgent_signals()
        self.signal_vecs = embedder.embed(self.signals)
        self._load_catalogue()
        self._load_complaints()

    # ---- reference texts and stored complaints ---------------------------------------------
    def _load_catalogue(self):
        extra = [(row["department"], row["text"]) for row in self.db.execute("SELECT * FROM catalogue_extra")]
        self.catalogue = load_catalogue() + extra
        self.catalogue_vecs = self.embedder.embed([line for _, line in self.catalogue])

    def _load_complaints(self):
        self.rows = [dict(row) for row in self.db.execute("SELECT * FROM complaints ORDER BY id")]
        vecs = [np.frombuffer(row.pop("vec"), dtype=np.float32) for row in self.rows]
        self.vecs = np.vstack(vecs) if vecs else np.zeros((0, config.DIM), dtype=np.float32)

    def add_catalogue_line(self, department, text):
        """An officer teaches the desk a new kind of problem for a department."""
        with self.lock:
            self.db.execute("INSERT INTO catalogue_extra VALUES (?, ?)", (department, text.strip()))
            self.db.commit()
            self._load_catalogue()

    def _insert(self, row, vec):
        columns = [c for c in row if c != "id"]
        cursor = self.db.execute(
            f"INSERT INTO complaints ({', '.join(columns)}, vec) VALUES ({', '.join('?' * (len(columns) + 1))})",
            [row[c] for c in columns] + [vec.astype(np.float32).tobytes()])
        row["id"] = cursor.lastrowid
        if row.get("issue_id") is None:
            row["issue_id"] = row["id"]
            self.db.execute("UPDATE complaints SET issue_id = id WHERE id = ?", (row["id"],))
        self.db.commit()
        self.rows.append(row)
        self.vecs = np.vstack([self.vecs, vec.astype(np.float32)[None, :]])
        return row

    @staticmethod
    def _row(text, ward, **fields):
        row = {"text": text.strip(), "ward": ward or None, "script": detect_script(text),
               "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "department": None, "verified": 0, "match_score": None, "margin": None, "needs_review": 0,
               "urgent": 0, "urgent_score": None, "issue_id": None, "duplicate_similarity": None,
               "status": "open"}
        row.update(fields)
        return row

    def reset(self, history):
        """Clears the desk and loads past complaints that an officer has already verified."""
        with self.lock:
            self.db.execute("DELETE FROM complaints")
            self.db.execute("DELETE FROM catalogue_extra")
            self.db.execute("DELETE FROM sqlite_sequence WHERE name = 'complaints'")
            self.db.commit()
            self._load_catalogue()
            self.rows, self.vecs = [], np.zeros((0, config.DIM), dtype=np.float32)
            issue_of_incident = {}
            vecs = self.embedder.embed([item["text"] for item in history], config.INCIDENT_INSTRUCTION)
            for item, vec in zip(history, vecs):
                row = self._row(item["text"], item["ward"], department=item["department"], verified=1,
                                urgent=int(item["urgent"]), issue_id=issue_of_incident.get(item["incident_id"]))
                issue_of_incident.setdefault(item["incident_id"], self._insert(row, vec)["issue_id"])

    # ---- the pipeline for one incoming complaint -------------------------------------------
    def analyze(self, text, ward=None):
        """Two model calls per complaint, then arithmetic: department, urgency, repeat."""
        routing_vec = self.embedder.embed([text], config.ROUTING_INSTRUCTION)[0]
        incident_vec = self.embedder.embed([text], config.INCIDENT_INSTRUCTION)[0]
        with self.lock:
            ranked = routing.rank_departments(routing_vec, self.catalogue_vecs, [d for d, _ in self.catalogue])
            gap = routing.margin(ranked)
            urgent_score, signal = routing.urgency(routing_vec, self.signal_vecs)
            open_rows = [i for i, row in enumerate(self.rows) if row["status"] == "open"]
            match = routing.find_duplicate(
                incident_vec, self.vecs[open_rows], [self.rows[i]["ward"] for i in open_rows], ward)
            duplicate = None
            if match:
                matched = self.rows[open_rows[match[0]]]
                duplicate = {"similarity": round(match[1], 3), "issue": self._issue(matched["issue_id"])}
            urgent = urgent_score >= config.URGENT_THRESHOLD
            result = {
                "department": ranked[0][0],
                "match_score": round(ranked[0][1], 3),
                "margin": round(gap, 3),
                "needs_review": routing.needs_review(ranked),
                "ranking": [{"department": department, "score": round(score, 3), "line": self.catalogue[index][1]}
                            for department, score, index in ranked[:3]],
                "urgent": urgent,
                "urgent_score": round(urgent_score, 3),
                "urgent_signal": self.signals[signal] if urgent else None,
                "script": detect_script(text),
                "duplicate": duplicate,
            }
        return result, incident_vec

    def submit(self, text, ward=None, force_new=False):
        result, vec = self.analyze(text, ward)
        with self.lock:
            duplicate = None if force_new else result["duplicate"]
            row = self._row(text, ward, department=result["department"], match_score=result["match_score"],
                            margin=result["margin"], needs_review=int(result["needs_review"]),
                            urgent=int(result["urgent"]), urgent_score=result["urgent_score"])
            if duplicate:
                # A repeat joins the existing issue and follows the department that issue already has.
                row["issue_id"] = duplicate["issue"]["id"]
                row["duplicate_similarity"] = duplicate["similarity"]
                row["department"] = duplicate["issue"]["department"]
                row["verified"] = int(duplicate["issue"]["verified"])
                row["needs_review"] = int(duplicate["issue"]["needs_review"])
            row = self._insert(row, vec)
            result["complaint_id"] = row["id"]
            result["issue"] = self._issue(row["issue_id"])
            result["joined_existing_issue"] = bool(duplicate)
        return result

    # ---- officer actions -------------------------------------------------------------------
    def _update(self, ids, **fields):
        assignments = ", ".join(f"{column} = ?" for column in fields)
        self.db.executemany(f"UPDATE complaints SET {assignments} WHERE id = ?",
                            [list(fields.values()) + [i] for i in ids])
        self.db.commit()
        for row in self.rows:
            if row["id"] in ids:
                row.update(fields)

    def _members(self, issue_id):
        return [row for row in self.rows if row["issue_id"] == issue_id]

    def confirm(self, issue_id, department):
        """Officer confirms or corrects the department of an issue."""
        with self.lock:
            self._update({row["id"] for row in self._members(issue_id)},
                         department=department, verified=1, needs_review=0)
            return self._issue(issue_id)

    def set_urgent(self, issue_id, urgent):
        with self.lock:
            self._update({row["id"] for row in self._members(issue_id)}, urgent=int(urgent))
            return self._issue(issue_id)

    def resolve(self, issue_id):
        with self.lock:
            self._update({row["id"] for row in self._members(issue_id)}, status="resolved")
            return self._issue(issue_id)

    def split(self, complaint_id):
        """Officer says a complaint is not a repeat: it becomes its own issue."""
        with self.lock:
            self._update({complaint_id}, issue_id=complaint_id, duplicate_similarity=None)
            return self._issue(complaint_id)

    # ---- views -----------------------------------------------------------------------------
    def _issue(self, issue_id):
        members = self._members(issue_id)
        if not members:
            return None
        first = members[0]
        return {
            "id": issue_id,
            "department": first["department"],
            "ward": next((m["ward"] for m in members if m["ward"]), None),
            "status": first["status"],
            "urgent": any(m["urgent"] for m in members),
            "needs_review": any(m["needs_review"] for m in members),
            "verified": all(m["verified"] for m in members),
            "match_score": first["match_score"],
            "reports": len(members),
            "scripts": sorted({m["script"] for m in members}),
            "latest_at": max(m["created_at"] for m in members),
            "complaints": [{"id": m["id"], "text": m["text"], "script": m["script"], "ward": m["ward"],
                            "duplicate_similarity": m["duplicate_similarity"]} for m in members],
        }

    def issues(self, status="open"):
        with self.lock:
            ids = list(dict.fromkeys(row["issue_id"] for row in self.rows))
            issues = [self._issue(i) for i in ids]
        issues = [issue for issue in issues if issue["status"] == status]
        # Unverified first, then urgent, then the most-reported, newest first within a tie.
        issues.sort(key=lambda issue: (issue["latest_at"], issue["id"]), reverse=True)
        issues.sort(key=lambda issue: (issue["verified"], not issue["urgent"], -issue["reports"]))
        return issues

    def summary(self):
        open_issues = self.issues("open")
        per_department = {d["id"]: 0 for d in self.departments}
        for issue in open_issues:
            per_department[issue["department"]] = per_department.get(issue["department"], 0) + 1
        reports = sum(issue["reports"] for issue in open_issues)
        return {"open_issues": len(open_issues), "open_reports": reports,
                "repeats_grouped": reports - len(open_issues),
                "urgent": sum(issue["urgent"] for issue in open_issues),
                "needs_review": sum(issue["needs_review"] for issue in open_issues),
                "new": sum(not issue["verified"] for issue in open_issues),
                "catalogue_lines": len(self.catalogue),
                "per_department": per_department}
