"""
Search official FDA drug labels (built by kg/build_label_index.py into
data/processed/labels.sqlite).

The knowledge graph tells us WHICH drug the user means (its ingredients); this
module finds that drug's representative FDA label and returns the label passages
that best match the question (SQLite full-text search with BM25 ranking).
"""
from __future__ import annotations

import os
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any

from .config import REPO_ROOT

DEFAULT_DB = REPO_ROOT / "data" / "processed" / "labels.sqlite"
DAILYMED = "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid="
STOPWORDS = set("""a an and are as at be by can could do does did for from has have how i if in
into is it its me my of on or should so than that the their them then there these this to
was what when where which while who why will with would you your about any use used take
taking drug drugs medicine medication label fda tell please much many""".split())

# Words in a question -> label sections most likely to answer it
SECTION_HINTS = [
    (r"side effect|adverse|reaction", ["adverse_reactions", "boxed_warning", "warnings_and_cautions", "warnings"]),
    (r"interact|alcohol|grapefruit|together with|combine|mix", ["drug_interactions", "warnings_and_cautions", "warnings", "when_using", "ask_doctor_or_pharmacist"]),
    (r"pregnan|breast|nursing|lactat", ["pregnancy", "pregnancy_or_breast_feeding", "lactation", "nursing_mothers", "use_in_specific_populations"]),
    (r"dose|dosage|dosing|how much|how often|mg a day|maximum", ["dosage_and_administration", "dosage_forms_and_strengths"]),
    (r"used for|treat|indicat|what is .* for|purpose", ["indications_and_usage", "purpose"]),
    (r"overdos|too much", ["overdosage"]),
    (r"warning|danger|risk|safe", ["boxed_warning", "warnings_and_cautions", "warnings", "contraindications", "do_not_use"]),
    (r"should not|contraindicat|avoid|who can't|who cannot", ["contraindications", "do_not_use", "ask_doctor"]),
    (r"child|kid|pediatric", ["pediatric_use", "dosage_and_administration"]),
    (r"elderly|older|geriatric", ["geriatric_use"]),
]


# Table layout (kg/build_label_index.py writes it, this module reads it)
SCHEMA = """
CREATE TABLE labels (label_key TEXT PRIMARY KEY, set_id TEXT UNIQUE, kind TEXT,
    title TEXT, brand_name TEXT, generic_name TEXT, manufacturer TEXT,
    application TEXT, effective_time TEXT);
CREATE TABLE label_ingredient_sets (label_key TEXT, ingredient_set TEXT, kind TEXT,
    brand_rxcui TEXT);  -- '' = the representative label for these ingredients
CREATE INDEX lis_set ON label_ingredient_sets(ingredient_set);
CREATE TABLE label_sections (label_key TEXT, section TEXT, title TEXT, chars INTEGER);
CREATE VIRTUAL TABLE passages USING fts5(
    text, label_key, section UNINDEXED, passage_no UNINDEXED,
    tokenize = 'porter unicode61');
CREATE TABLE info (key TEXT PRIMARY KEY, value TEXT);
"""


def _date(yyyymmdd: str) -> str:
    return f"{yyyymmdd[:4]}-{yyyymmdd[4:6]}-{yyyymmdd[6:8]}" if len(yyyymmdd or "") == 8 else yyyymmdd


class LabelIndex:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path or os.getenv("TRUSTMED_LABELS_DB", DEFAULT_DB))
        self._local = threading.local()

    @property
    def available(self) -> bool:
        """True if the label database exists and was fully built (an interrupted
        build leaves a file without its 'info' rows)."""
        if not self.path.exists():
            return False
        try:
            return bool(self._db().execute("SELECT count(*) FROM info").fetchone()[0])
        except sqlite3.Error:
            return False

    def _db(self) -> sqlite3.Connection:
        db = getattr(self._local, "db", None)
        if db is None:
            db = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True)
            db.row_factory = sqlite3.Row
            self._local.db = db
        return db

    def info(self) -> dict[str, str]:
        return {r["key"]: r["value"] for r in self._db().execute("SELECT key, value FROM info")}

    def labels_for(self, ingredient_rxcuis: list[str], brand_rxcui: str | None = None
                   ) -> list[dict[str, Any]]:
        """Labels for this ingredient combination: the brand's own label first (if a
        brand is given and has one), then FDA-approved before unapproved, then
        prescription before over-the-counter."""
        key = ",".join(sorted(ingredient_rxcuis, key=int))
        rows = self._db().execute("""
            SELECT l.*, s.brand_rxcui AS brand_rxcui FROM label_ingredient_sets s
            JOIN labels l USING (label_key)
            WHERE s.ingredient_set = ? AND (s.brand_rxcui = '' OR s.brand_rxcui = ?)
            ORDER BY (s.brand_rxcui = ?) DESC,
                     (l.application GLOB 'NDA*' OR l.application GLOB 'ANDA*'
                      OR l.application GLOB 'BLA*') DESC,   -- FDA-approved labels first
                     (l.kind = 'rx') DESC""",
            (key, brand_rxcui or "", brand_rxcui or "")).fetchall()
        out, seen = [], set()
        for r in rows:
            if r["label_key"] not in seen:
                seen.add(r["label_key"])
                out.append(dict(r))
        return out

    def sections(self, label_key: str) -> list[dict[str, Any]]:
        return [dict(r) for r in self._db().execute(
            "SELECT section, title, chars FROM label_sections WHERE label_key = ?", (label_key,))]

    def search(self, label_key: str, question: str, sections: list[str] | None = None,
               limit: int = 4) -> list[dict[str, Any]]:
        words = [w for w in re.findall(r"[a-z0-9]+", (question or "").lower())
                 if len(w) >= 3 and w not in STOPWORDS]
        sec_filter = ""
        params: list[Any] = []
        if sections:
            sec_filter = f" AND section IN ({','.join('?' * len(sections))})"
            params = list(sections)
        rows = []
        if words:
            match = f'label_key:{label_key} AND (' + " OR ".join(f'"{w}"' for w in words) + ")"
            rows = self._db().execute(
                f"""SELECT section, passage_no, text, bm25(passages) AS rank FROM passages
                    WHERE passages MATCH ?{sec_filter} ORDER BY rank LIMIT ?""",
                [match] + params + [limit]).fetchall()
        if not rows and sections:  # nothing matched the words: start of the requested sections
            rows = self._db().execute(
                f"""SELECT section, passage_no, text, 0 AS rank FROM passages
                    WHERE passages MATCH ?{sec_filter} AND passage_no < 2
                    ORDER BY passage_no LIMIT ?""",
                [f"label_key:{label_key}"] + params + [limit]).fetchall()
        return [dict(r) for r in rows]


def guess_sections(question: str) -> list[str] | None:
    q = (question or "").lower()
    found: list[str] = []
    for pattern, secs in SECTION_HINTS:
        if re.search(pattern, q):
            found += [s for s in secs if s not in found]
    return found or None


def search_drug_label(graph, index: LabelIndex, rxcui: str, question: str,
                      sections: list[str] | None = None, label_type: str | None = None,
                      limit: int = 4) -> dict[str, Any]:
    """Tool: passages from the FDA label of a drug (ingredient, brand or product)."""
    if not index.available:
        return {"ok": False, "error": "Drug labels are not installed on this server."}
    target = graph.ingredient_set(rxcui)
    if not target["ok"]:
        return target
    brand = target.get("brand_rxcui")
    labels = index.labels_for([i["rxcui"] for i in target["ingredients"]], brand)
    if label_type in ("prescription", "otc"):
        want = "rx" if label_type == "prescription" else "otc"
        labels = [l for l in labels if l["kind"] == want] or labels
    if not labels:
        names = ", ".join(i["name"] for i in target["ingredients"])
        return {"ok": False, "error": f"No FDA label is linked to this exact ingredient "
                                      f"combination ({names}). For combination products, try "
                                      "the label of the specific product or each ingredient."}
    label = labels[0]
    secs = sections or guess_sections(question)
    hits = index.search(label["label_key"], question, secs, limit)
    if not hits and secs:                       # the guessed sections didn't help; search all
        hits = index.search(label["label_key"], question, None, limit)
    titles = {s["section"]: s["title"] for s in index.sections(label["label_key"])}
    return {
        "ok": True,
        "drug": {"rxcui": target["rxcui"], "name": target["name"]},
        "ingredients": target["ingredients"],
        "label": {"label_id": label["set_id"], "title": label["title"],
                  "manufacturer": label["manufacturer"], "application": label["application"],
                  "type": "prescription" if label["kind"] == "rx" else "over-the-counter",
                  "effective_date": _date(label["effective_time"]),
                  "url": DAILYMED + label["set_id"]},
        "label_scope": ("the label of this brand" if brand and label["brand_rxcui"] == brand
                        else "a representative label for these active ingredients (it may be "
                             "another company's product; say which one)"),
        "other_label_types": [("prescription" if l["kind"] == "rx" else "over-the-counter")
                              for l in labels[1:]],
        "passages": [{"section": titles.get(h["section"], h["section"]), "text": h["text"]}
                     for h in hits],
        "has_boxed_warning": "boxed_warning" in titles,
        "available_sections": sorted(titles),
        "note": "Text from the FDA drug label (via openFDA/DailyMed). Report only what these "
                "passages say; this is general label information, not personal advice.",
    }
