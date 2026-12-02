"""Retrieval ablation on the 6,546-product catalog: keyword only, LSA only, first-version rules,
MiniLM only, and the hybrid we ship.

With thousands of products a query can have dozens of right answers, so recall is not measurable.
We use pooled relevance judgments instead: the top 3 of every method are pooled per query and
each (query, product) pair is labelled once in relevance_labels.json. Metrics:
  P@3   share of the top 3 that are relevant (an empty slot counts as not relevant)
  Hit@3 at least one relevant product in the top 3
  MRR@3 1 / rank of the first relevant product
Negatives ask for things a toy catalog cannot carry; the right answer is an empty list.

  python evaluation/retrieval.py --pool   # list unlabelled pairs (writes evaluation/relevance_pool.json)
  python evaluation/retrieval.py          # score every method
"""

import argparse, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from catalog import MODES, index, passes_filters, search
from settings import ROOT, now, save_json

DEV = [
    ("D01", "jigsaw puzzle", {"budget": 20}),
    ("D02", "penguin plush", {"budget": 15}),
    ("D03", "poodle stuffed animal", {}),
    ("D04", "wooden puzzle", {"budget": 15, "required": ["wooden"]}),
    ("D05", "snake soft toy", {"budget": 15}),
    ("D06", "magnetic game", {"brand": "Melissa & Doug"}),
    ("D07", "jigsaw puzzle", {"piece_min": 350, "piece_max": 450}),
    ("D08", "penguin plush", {"budget": 12.29, "inclusive": True}),
    ("D09", "koala rattle", {}),
    ("D10", "unicorn coloring roll", {"budget": 10}),
]
HELD = json.loads((ROOT / "evaluation/retrieval_heldout.json").read_text())
LABELS_PATH = ROOT / "evaluation/relevance_labels.json"
FILTER_KEYS = (
    "budget",
    "inclusive",
    "brand",
    "required",
    "piece_min",
    "piece_max",
    "min_price",
    "exclude_brands",
    "exclude_terms",
    "child_age",
)


def queries():
    dev = [("dev", qid, q, kw) for qid, q, kw in DEV]
    held = [("heldout", h["id"], h["query"], h["filters"]) for h in HELD["queries"]]
    return dev + held


def modes():
    return [m for m in MODES if m not in ("dense", "hybrid") or index()[4] is not None]


def constraints_ok(hits, filters):
    args = {k: filters.get(k) for k in FILTER_KEYS}
    args["inclusive"] = bool(args["inclusive"])
    return all(passes_filters(r, **args) for r in hits)


def pool():
    labels = json.loads(LABELS_PATH.read_text()) if LABELS_PATH.exists() else {}
    todo = {}
    for _, qid, q, kw in queries():
        for mode in modes():
            for r in search(q, limit=3, mode=mode, **kw):
                if r["sku"] not in labels.get(qid, {}):
                    todo.setdefault(qid, {"query": q, "filters": kw, "items": {}})
                    todo[qid]["items"][r["sku"]] = {
                        "title": r["title"][:120],
                        "category": (r["category"] or "").split("|")[-1].strip(),
                        "price": r["price"],
                    }
    save_json(ROOT / "evaluation/relevance_pool.json", todo)
    print(sum(len(v["items"]) for v in todo.values()), "unlabelled pairs")


def evaluate(mode, labels, split):
    rows = []
    for s, qid, q, kw in queries():
        if s != split:
            continue
        hits = search(q, limit=3, mode=mode, **kw)
        rel = [
            labels[qid][r["sku"]] for r in hits
        ]  # KeyError means: run --pool and label
        first = next((i + 1 for i, x in enumerate(rel) if x), None)
        rows.append(
            dict(
                id=qid,
                query=q,
                filters=kw,
                retrieved=[r["sku"] for r in hits],
                relevant=rel,
                p_at_3=sum(rel) / 3,
                hit_at_3=bool(first),
                rr_at_3=1 / first if first else 0.0,
                constraints_ok=constraints_ok(hits, kw),
            )
        )
    n = len(rows)
    return rows, dict(
        p_at_3=round(sum(r["p_at_3"] for r in rows) / n, 3),
        hit_at_3=round(sum(r["hit_at_3"] for r in rows) / n, 3),
        mrr_at_3=round(sum(r["rr_at_3"] for r in rows) / n, 3),
        constraint_accuracy=round(sum(r["constraints_ok"] for r in rows) / n, 3),
    )


def main():
    labels = json.loads(LABELS_PATH.read_text())
    negatives = [(h["id"], h["query"], h["filters"]) for h in HELD["negatives"]]
    table, detail = [], {}
    for mode in modes():
        dev_rows, dev_sum = evaluate(mode, labels, "dev")
        held_rows, held_sum = evaluate(mode, labels, "heldout")
        empty = [not search(q, limit=3, mode=mode, **kw) for _, q, kw in negatives]
        table.append(
            dict(
                mode=mode,
                dev=dev_sum,
                heldout=held_sum,
                negatives_correctly_empty=f"{sum(empty)}/{len(empty)}",
            )
        )
        detail[mode] = dict(dev=dev_rows, heldout=held_rows)
        print(
            mode.ljust(8),
            "dev",
            dev_sum,
            "| held-out",
            held_sum,
            "| negatives empty",
            f"{sum(empty)}/{len(empty)}",
        )
    save_json(
        ROOT / "evidence/retrieval_scorecard.json",
        dict(
            at=now(),
            catalog_size=len(index()[0]),
            metric_note="Pooled relevance judgments; see evaluation/relevance_labels.json.",
            summary=table,
            # The first submission's code on its own 48-product catalog, for reference only.
            first_submission_48_items=dict(
                heldout=dict(recall_at_3=0.5, mrr_at_3=0.5),
                negatives_correctly_empty="4/4",
            ),
            queries=detail,
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--pool", action="store_true")
    pool() if p.parse_args().pool else main()
