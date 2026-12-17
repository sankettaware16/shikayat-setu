"""Evaluation of Shikayat Setu: routing, repeat detection and urgency, against keyword search.

Uses the same functions the app uses (src/routing.py) and the same vectors (the embedding cache),
so it runs without the API once the cache is filled.

Run with:  python -m evaluation.run_eval
Writes RESULTS.md, results.json, routing_outputs.csv and duplicate_outputs.csv next to this file.
"""
import csv
import json
import math
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from src import config, routing
from src.desk import load_catalogue, load_departments, load_urgent_signals
from src.embedder import Embedder

HERE = Path(__file__).resolve().parent
LANG_NAMES = {"en": "English", "hi": "Hindi", "mr": "Marathi", "bn": "Bengali", "ta": "Tamil", "te": "Telugu",
              "gu": "Gujarati", "kn": "Kannada", "ml": "Malayalam", "pa": "Punjabi", "or": "Odia",
              "ur": "Urdu", "as": "Assamese", "hi-Latn": "Hinglish (Hindi in Latin letters)"}


def load(name):
    path = config.DATA_DIR / f"complaints_{name}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# ---- keyword baselines: TF-IDF cosine over words, and over character n-grams ---------------------
def word_tokens(text):
    return re.findall(r"\w+", text.lower())


def char_tokens(text):
    text = " ".join(word_tokens(text))
    return [text[i:i + n] for n in (2, 3, 4) for i in range(len(text) - n + 1)]


def tfidf_matrix(texts, tokenizer):
    """Dense L2-normalised TF-IDF rows. The sets here are a few hundred texts, so dense is fine."""
    docs = [Counter(tokenizer(text)) for text in texts]
    vocabulary = {term: i for i, term in enumerate(sorted({t for doc in docs for t in doc}))}
    document_frequency = Counter(t for doc in docs for t in doc)
    matrix = np.zeros((len(texts), len(vocabulary)), dtype=np.float32)
    for row, doc in enumerate(docs):
        for term, count in doc.items():
            idf = math.log((1 + len(texts)) / (1 + document_frequency[term])) + 1
            matrix[row, vocabulary[term]] = (1 + math.log(count)) * idf
    matrix /= np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-9)
    # The vocabulary can be 100,000 columns wide. Swap the rows for short ones with exactly the
    # same dot products (a factor of the similarity matrix), so the stream simulations stay fast.
    values, vectors = np.linalg.eigh((matrix @ matrix.T).astype(np.float64))
    return (vectors * np.sqrt(np.clip(values, 0, None))).astype(np.float32)


# ---- routing -------------------------------------------------------------------------------------
def route_all(query_vecs, reference_vecs, reference_departments):
    """Ranks departments for every query. Each ranking is [(department, similarity, line index)]."""
    return [routing.rank_departments(q, reference_vecs, reference_departments) for q in query_vecs]


def accuracy(rankings, truth, top=1):
    hits = sum(any(row[0] == true for row in ranking[:top]) for ranking, true in zip(rankings, truth))
    return hits / len(truth) if truth else 0.0


def knn_route(query_vecs, example_vecs, example_departments, k=5):
    """The alternative we tried first: a vote of the k most similar past complaints."""
    rankings = []
    for q in query_vecs:
        sims = example_vecs @ q
        votes = Counter()
        for index in np.argsort(-sims)[:k]:
            votes[example_departments[index]] += float(sims[index])
        rankings.append([(department, score, None) for department, score in votes.most_common()])
    return rankings


def precision_recall(predicted, actual):
    tp = sum(p and a for p, a in zip(predicted, actual))
    precision = tp / sum(predicted) if sum(predicted) else 0.0
    recall = tp / sum(actual) if sum(actual) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": precision, "recall": recall, "f1": f1, "flagged": int(sum(predicted)), "actual": int(sum(actual))}


# ---- repeat detection ----------------------------------------------------------------------------
def duplicate_stream(vecs, items, history_idx, stream_idx, threshold, use_ward=True):
    """Complaints arrive one at a time on top of the history, as in the app.

    Returns per-arrival records: is it truly a repeat of an earlier arrival, was it flagged,
    and was it attached to the right incident.
    """
    seen = list(history_idx)
    records = []
    for q in stream_idx:
        earlier_incidents = {items[i]["incident_id"] for i in seen}
        is_repeat = items[q]["incident_id"] in earlier_incidents
        match = routing.find_duplicate(vecs[q], vecs[seen], [items[i]["ward"] for i in seen],
                                       items[q]["ward"], threshold, use_ward)
        matched = seen[match[0]] if match else None
        records.append({"index": q, "is_repeat": is_repeat, "flagged": match is not None,
                        "matched": matched, "similarity": match[1] if match else None,
                        "correct": matched is not None and items[matched]["incident_id"] == items[q]["incident_id"]})
        seen.append(q)
    return records


def prf(records):
    flagged = sum(r["flagged"] for r in records)
    repeats = sum(r["is_repeat"] for r in records)
    correct = sum(r["correct"] for r in records)
    precision = correct / flagged if flagged else 0.0
    recall = correct / repeats if repeats else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": precision, "recall": recall, "f1": f1, "flagged": flagged, "repeats": repeats}


def mean_prf(vecs, items, history_idx, stream_idx, threshold, use_ward=True, orders=5):
    runs = []
    for seed in range(orders):
        order = list(stream_idx)
        random.Random(seed).shuffle(order)
        runs.append(prf(duplicate_stream(vecs, items, history_idx, order, threshold, use_ward)))
    return {key: float(np.mean([run[key] for run in runs])) for key in runs[0]}


def best_threshold(vecs, items, stream_idx, grid):
    """Picks the repeat threshold on the development stream (history complaints only).

    A wrong merge hides a complaint, which is worse than a missed merge, so we take the strictest
    threshold whose F1 is within one point of the best.
    """
    scored = [(mean_prf(vecs, items, [], stream_idx, t)["f1"], t) for t in grid]
    best = max(f1 for f1, _ in scored)
    return max(t for f1, t in scored if f1 >= best - 0.01)


def pct(value):
    return f"{100 * value:.1f}%"


def main():
    departments = load_departments()
    catalogue = load_catalogue()
    signals = load_urgent_signals()
    history, test = load("history"), load("test")
    items = history + test
    texts = [item["text"] for item in items]
    labels = [item["department"] for item in items]
    H = list(range(len(history)))
    T = list(range(len(history), len(items)))
    truth = [labels[i] for i in T]

    embedder = Embedder()
    routing_vecs = embedder.embed(texts, config.ROUTING_INSTRUCTION)
    incident_vecs = embedder.embed(texts, config.INCIDENT_INSTRUCTION)
    plain_vecs = embedder.embed(texts)  # no instruction, only for the comparison rows
    catalogue_vecs = embedder.embed([line for _, line in catalogue])
    catalogue_departments = [department for department, _ in catalogue]
    signal_vecs = embedder.embed(signals)

    # Keyword baselines see the same texts: catalogue lines and complaints in one vocabulary.
    lexical_texts = texts + [line for _, line in catalogue]
    lexical = {"Keyword search (word TF-IDF)": tfidf_matrix(lexical_texts, word_tokens),
               "Character n-gram TF-IDF": tfidf_matrix(lexical_texts, char_tokens)}
    C = list(range(len(items), len(lexical_texts)))

    results = {"data": {"history_complaints": len(history), "test_complaints": len(test),
                        "history_incidents": len({i["incident_id"] for i in history}),
                        "test_incidents": len({i["incident_id"] for i in test}),
                        "departments": len(departments), "catalogue_lines": len(catalogue),
                        "urgent_signals": len(signals), "languages": sorted({i["lang"] for i in items})}}

    # ---- development: settings are chosen on the history split only ----------------------------
    dev_rankings = route_all(routing_vecs[H], catalogue_vecs, catalogue_departments)
    dev_truth = [labels[i] for i in H]
    margins = {}
    for line in (0.01, 0.02, 0.03, 0.04, 0.05):
        sure = [n for n, r in enumerate(dev_rankings) if routing.margin(r) >= line]
        margins[line] = {"share_flagged": 1 - len(sure) / len(H),
                         "accuracy_when_confident": accuracy([dev_rankings[n] for n in sure], [dev_truth[n] for n in sure])}
    dev_urgent_scores = [routing.urgency(routing_vecs[i], signal_vecs)[0] for i in H]
    dev_urgent_truth = [bool(items[i]["urgent"]) for i in H]
    urgent_grid = [round(0.50 + 0.01 * step, 2) for step in range(21)]
    best_urgent = max(urgent_grid, key=lambda t: precision_recall([s >= t for s in dev_urgent_scores], dev_urgent_truth)["f1"])
    duplicate_grid = [round(0.70 + 0.01 * step, 2) for step in range(23)]
    results["development"] = {
        "routing_accuracy_on_history": accuracy(dev_rankings, dev_truth),
        "review_margin_grid": margins, "used_review_margin": config.REVIEW_MARGIN,
        "used_min_match": config.MIN_MATCH,
        "best_urgent_threshold": best_urgent, "used_urgent_threshold": config.URGENT_THRESHOLD,
        "best_duplicate_threshold": best_threshold(incident_vecs, items, H, duplicate_grid),
        "used_duplicate_threshold": config.DUPLICATE_THRESHOLD,
    }

    # ---- routing on the test split -------------------------------------------------------------
    product = route_all(routing_vecs[T], catalogue_vecs, catalogue_departments)
    keyword_name = "Keyword search (word TF-IDF)"
    rows = {"Param 2 Embedding, problem catalogue (the product)": product}
    for name, matrix in lexical.items():
        rows[f"{name}, same catalogue"] = route_all(matrix[T], matrix[C], catalogue_departments)
    rows["Param 2 Embedding, vote of 5 nearest past complaints (no catalogue)"] = knn_route(
        plain_vecs[T], plain_vecs[H], [labels[i] for i in H])
    rows["Keyword search, vote of 5 nearest past complaints"] = knn_route(
        lexical[keyword_name][T], lexical[keyword_name][H], [labels[i] for i in H])
    results["routing"] = {name: {"top1": accuracy(r, truth), "top3": accuracy(r, truth, 3)} for name, r in rows.items()}
    keyword = rows[f"{keyword_name}, same catalogue"]
    keyword_history = rows["Keyword search, vote of 5 nearest past complaints"]

    per_language = {}
    for lang in LANG_NAMES:
        positions = [n for n, i in enumerate(T) if items[i]["lang"] == lang]
        if positions:
            pick = lambda rankings: accuracy([rankings[n] for n in positions], [truth[n] for n in positions])
            per_language[lang] = {"n": len(positions), "param2": pick(product), "keyword": pick(keyword),
                                  "keyword_history": pick(keyword_history)}
    results["routing_per_language"] = per_language

    per_department = {}
    for d in departments:
        positions = [n for n in range(len(T)) if truth[n] == d["id"]]
        if positions:
            per_department[d["id"]] = accuracy([product[n] for n in positions], [truth[n] for n in positions])
    results["routing_per_department"] = per_department
    confusions = Counter((truth[n], product[n][0][0]) for n in range(len(T)) if product[n][0][0] != truth[n])
    results["routing_confusions"] = [{"true": a, "predicted": b, "count": c} for (a, b), c in confusions.most_common(8)]

    sure = [n for n in range(len(T)) if not routing.needs_review(product[n])]
    unsure = [n for n in range(len(T)) if routing.needs_review(product[n])]
    results["review_flag"] = {
        "share_flagged": len(unsure) / len(T),
        "accuracy_when_confident": accuracy([product[n] for n in sure], [truth[n] for n in sure]),
        "accuracy_when_flagged": accuracy([product[n] for n in unsure], [truth[n] for n in unsure])}

    # How many catalogue lines per department does routing need?
    by_department = defaultdict(list)
    for index, department in enumerate(catalogue_departments):
        by_department[department].append(index)
    catalogue_size = {}
    for n in (1, 2, 4, 6):
        scores = []
        for seed in range(5):
            rng = random.Random(seed)
            keep = [i for lines in by_department.values() for i in rng.sample(lines, min(n, len(lines)))]
            scores.append(accuracy(route_all(routing_vecs[T], catalogue_vecs[keep],
                                             [catalogue_departments[i] for i in keep]), truth))
        catalogue_size[n] = float(np.mean(scores))
    catalogue_size["all"] = accuracy(product, truth)
    results["routing_by_catalogue_size"] = catalogue_size

    # ---- repeat detection on the test stream ---------------------------------------------------
    duplicates = {
        "Param 2 Embedding + ward check (the product)": mean_prf(incident_vecs, items, H, T, config.DUPLICATE_THRESHOLD),
        "Param 2 Embedding, no ward check": mean_prf(incident_vecs, items, H, T, config.DUPLICATE_THRESHOLD, use_ward=False)}
    plain_threshold = best_threshold(plain_vecs, items, H, duplicate_grid)
    duplicates["Param 2 Embedding without the incident instruction + ward check"] = {
        **mean_prf(plain_vecs, items, H, T, plain_threshold), "threshold": plain_threshold}
    for name, matrix in lexical.items():
        threshold = best_threshold(matrix, items, H, [round(0.05 * step, 2) for step in range(1, 19)])
        duplicates[f"{name} + ward check"] = {**mean_prf(matrix, items, H, T, threshold), "threshold": threshold}
    results["duplicates"] = duplicates

    order = list(T)
    random.Random(0).shuffle(order)
    stream = duplicate_stream(incident_vecs, items, H, order, config.DUPLICATE_THRESHOLD)
    results["duplicate_grouping"] = {"complaints": len(order),
                                     "issues_created": len(order) - sum(r["flagged"] for r in stream),
                                     "true_incidents": len({items[i]["incident_id"] for i in order})}

    # ---- urgency -------------------------------------------------------------------------------
    urgent_scores = [routing.urgency(routing_vecs[i], signal_vecs)[0] for i in T]
    predicted = [score >= config.URGENT_THRESHOLD for score in urgent_scores]
    actual = [bool(items[i]["urgent"]) for i in T]
    results["urgency"] = precision_recall(predicted, actual)

    # ---- outputs -------------------------------------------------------------------------------
    with open(HERE / "routing_outputs.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["incident_id", "language", "complaint", "true_department", "product_department",
                         "matched_catalogue_line", "similarity", "margin", "sent_for_review", "product_correct",
                         "keyword_search_department", "keyword_correct", "truly_urgent", "product_urgent"])
        for n, i in enumerate(T):
            department, score, line = product[n][0]
            writer.writerow([items[i]["incident_id"], items[i]["lang"], items[i]["text"], truth[n], department,
                             catalogue[line][1], f"{score:.3f}", f"{routing.margin(product[n]):.3f}",
                             routing.needs_review(product[n]), department == truth[n],
                             keyword[n][0][0], keyword[n][0][0] == truth[n], actual[n], predicted[n]])
    with open(HERE / "duplicate_outputs.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["arrival", "incident_id", "language", "ward", "complaint", "truly_a_repeat",
                         "product_flagged_repeat", "similarity", "matched_incident_id", "matched_language",
                         "matched_complaint", "attached_to_right_incident"])
        for n, r in enumerate(stream, 1):
            item, matched = items[r["index"]], items[r["matched"]] if r["matched"] is not None else None
            writer.writerow([n, item["incident_id"], item["lang"], item["ward"], item["text"], r["is_repeat"],
                             r["flagged"], f"{r['similarity']:.3f}" if r["flagged"] else "",
                             matched["incident_id"] if matched else "", matched["lang"] if matched else "",
                             matched["text"] if matched else "", r["correct"]])
    (HERE / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    write_report(results, departments)
    print(json.dumps({k: v for k, v in results.items() if k != "data"}, indent=1))


def write_report(r, departments):
    names = {d["id"]: d["name"] for d in departments}
    data, dev = r["data"], r["development"]
    lines = [
        "# Evaluation results",
        "",
        "Generated by `python -m evaluation.run_eval`. Do not edit by hand.",
        "",
        "## Setup",
        "",
        f"- {data['test_complaints']} test complaints about {data['test_incidents']} incidents, in {len(data['languages'])} "
        f"languages, across {data['departments']} departments. The desk has never seen them.",
        f"- {data['history_complaints']} history complaints ({data['history_incidents']} other incidents) are already on the "
        "desk when the test complaints arrive. All settings were chosen on this history split only.",
        "- Every incident is reported 4 times, each time in a different language, so every repeat is a cross-language repeat.",
        "- For every kind of problem in the test split, the history holds a look-alike incident of the same kind in "
        "another ward. A repeat detector that only recognises the topic gets these wrong.",
        f"- Routing uses a problem catalogue of {data['catalogue_lines']} short English lines (about 8 per department). "
        "No complaint text is used to route.",
        "- The complaints are sample data written for this project (see the README), not real citizen records.",
        f"- Settings used: review margin {dev['used_review_margin']}, weak-match line {dev['used_min_match']}, repeat threshold {dev['used_duplicate_threshold']} "
        f"(best on history: {dev['best_duplicate_threshold']}), urgent threshold {dev['used_urgent_threshold']} "
        f"(best on history: {dev['best_urgent_threshold']}).",
        "",
        "## 1. Routing to the right department",
        "",
        "| Method | Correct department (top 1) | Correct in top 3 |",
        "|---|---|---|",
    ]
    for name, row in r["routing"].items():
        lines.append(f"| {name} | {pct(row['top1'])} | {pct(row['top3'])} |")
    lines += ["", "The catalogue is in English, so keyword search over it can only work for English complaints. "
              "The last row gives keyword search its best case: 300 past complaints in all 14 languages to match against.",
              "", "### By language", "",
              "| Language | Test complaints | Param 2 Embedding (product) | Keyword search, catalogue | Keyword search, past complaints |",
              "|---|---|---|---|---|"]
    for lang, row in r["routing_per_language"].items():
        lines.append(f"| {LANG_NAMES[lang]} | {row['n']} | {pct(row['param2'])} | {pct(row['keyword'])} | {pct(row['keyword_history'])} |")
    lines += ["", "### By department", "", "| Department | Param 2 Embedding (product) |", "|---|---|"]
    for dept, value in r["routing_per_department"].items():
        lines.append(f"| {names[dept]} | {pct(value)} |")
    if r["routing_confusions"]:
        lines += ["", "Most common mistakes (true department → where the product sent it):", ""]
        lines += [f"- {names[c['true']]} → {names[c['predicted']]}: {c['count']}" for c in r["routing_confusions"]]
    review = r["review_flag"]
    lines += ["", "### The \"needs review\" flag", "",
              f"- {pct(review['share_flagged'])} of test complaints have two departments nearly tied, or match no catalogue line well, and go to an officer to check.",
              f"- Routing accuracy on the rest: {pct(review['accuracy_when_confident'])}.",
              f"- Routing accuracy on the flagged ones: {pct(review['accuracy_when_flagged'])}."]
    lines += ["", "### How many catalogue lines does a department need?", "",
              "Random subsets of the catalogue, average of 5 draws.", "",
              "| Lines per department | Correct department |", "|---|---|"]
    for n, value in r["routing_by_catalogue_size"].items():
        lines.append(f"| {'all (6 to 9)' if n == 'all' else n} | {pct(value)} |")
    lines += ["", "## 2. Flagging repeats of the same incident", "",
              "Test complaints arrive one at a time on top of the history. A flag counts as right only when the "
              "complaint is attached to an earlier report of the same incident. Average of 5 arrival orders.", "",
              "| Method | Precision | Recall | F1 |", "|---|---|---|---|"]
    for name, row in r["duplicates"].items():
        lines.append(f"| {name} | {pct(row['precision'])} | {pct(row['recall'])} | {pct(row['f1'])} |")
    grouping = r["duplicate_grouping"]
    lines += ["", f"In one arrival order, the {grouping['complaints']} test complaints became {grouping['issues_created']} "
              f"issues on the desk. The true number of incidents is {grouping['true_incidents']}."]
    urgency = r["urgency"]
    lines += ["", "## 3. Urgency flag", "",
              f"{urgency['actual']} of the test complaints describe an immediate danger. The desk flagged "
              f"{urgency['flagged']}: precision {pct(urgency['precision'])}, recall {pct(urgency['recall'])}, "
              f"F1 {pct(urgency['f1'])}.", "",
              "## Files", "",
              "- `routing_outputs.csv`: every test complaint, the true department, what the product and keyword search returned.",
              "- `duplicate_outputs.csv`: one arrival order, with what each complaint was matched to.",
              "- `results.json`: all numbers above, plus the development grids."]
    (HERE / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
