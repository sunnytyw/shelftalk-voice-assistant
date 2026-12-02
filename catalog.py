"""Rebuildable private catalog with hybrid search.

Each record stores two vectors: a MiniLM sentence embedding (the default
semantic signal) and a TF-IDF + SVD (LSA) vector kept as an ablation baseline.
Search combines semantic similarity with keyword coverage; hard constraints
(price, brand, pieces, required words, exclusions) are metadata filters.
"""

import argparse, json, os, re, sqlite3
from contextlib import closing
from functools import lru_cache
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer, ENGLISH_STOP_WORDS
from sklearn.preprocessing import normalize
from settings import DATA

BRANDS = [
    "Aurora World",
    "Wild Republic",
    "Springbok",
    "Peppa Pig",
    "Woodstock",
    "Melissa & Doug",
    "LEGO",
    "Hot Wheels",
    "Mon AMI",
    "Schylling",
    "Guillow",
    "Funko",
    "VTech",
    "Mudpuppy",
    "Moonlite",
    "3Doodler",
    "Klutz",
    "Domez",
    "LeapFrog",
    "Top Trumps",
    "Mega Construx",
    "Anagram International",
    "DC Collectibles",
    "Baby Alive",
    "Barbie",
    "Disney",
    "The Learning Journey",
    "C&D Visionary",
    "Bachmann",
    "Vallejo",
    "TAMASHII NATIONS",
    "PLUS PLUS",
    "Creativity for Kids",
    "Squish-Dee-Lish",
]
# Woodstock and Peppa Pig are subjects/IP; neither is treated as a manufacturer.
BRANDS = [b for b in BRANDS if b not in {"Woodstock", "Peppa Pig", "Disney"}]
ALIASES = {
    "stuffed animal": "plush",
    "stuffed animals": "plush",
    "soft toy": "plush",
    "jigsaws": "jigsaw",
    "puzzles": "puzzle",
    "games": "game",
    "toys": "toy",
    "jigsaw": "jigsaw puzzle",
    "stuffed": "plush",
}
FILLER = (
    set(ENGLISH_STOP_WORDS)
    | set(
        "show find give like need want look looking recommend compare options option dollars dollar bucks current latest right price available availability stock today cheapest lowest cost buy historical catalog please two three versus priced compare currently any me prefer new now less within budget something than most least online makes several thank thanks fifteen twenty ten five thirty fifty inclusive tell total rated rating high highest eco friendly sustainable certified organic under below maximum max up between at most made material brand with including".split()
    )
    | set(
        # Who the gift is for does not describe the product itself.
        "kid kids child children niece nephew son daughter grandson granddaughter adult adults little year years old gift present someone family toy toys bucks cheaper cheap around about approximately roughly better best maybe sure theme themes kind type prices".split()
    )
)


def tokens(text):
    text = str(text or "").lower()
    for before, after in ALIASES.items():
        text = re.sub(r"\b" + before + r"\b", after, text)
    return set(re.findall(r"[a-z][a-z0-9]+", text)) - FILLER


def normalize_row(row):
    title = row["title"].strip()
    prices = re.findall(r"\$\s*(\d+(?:\.\d{1,2})?)", str(row.get("source_price", "")))
    # A range or conflicting dollar prices cannot establish a single item price.
    price = (
        float(prices[0])
        if prices and not re.search(r"[-–]\s*\$", str(row.get("source_price", "")))
        else None
    )
    brand = next(
        (b for b in BRANDS if re.match(re.escape(b) + r"\b", title, re.I)), None
    )
    counts = re.search(r"\b([0-9][0-9,]*)[- ]*(?:pieces?|pcs?)\b", title, re.I)
    return dict(
        pieces=int(counts[1].replace(",", "")) if counts else None,
        id=row["id"],
        doc_id="amz20-" + row["id"],
        sku=row["sku"],
        title=title,
        brand=brand,
        category=row.get("category"),
        price=price,
        rating=None,
        features=row.get("features") or "",
        ingredients=None,
        model_number=row.get("model_number"),
        age=readable_age(row.get("age")),
        min_age_years=min_age_years(row.get("age")),
        max_age_years=max_age_years(row.get("age")),
        source_url=row["source_url"],
    )


def min_age_years(text):
    """Manufacturer's minimum age in years: "3yearsandup" -> 3, "18months-10years" -> 1.5, "4-12years" -> 4."""
    t = str(text or "").lower()
    m = re.match(r"\s*(\d+(?:\.\d+)?)\s*(months?|years?)?", t)
    if not m:
        return None
    unit = m[2] or (re.search(r"(months?|years?)", t[m.end() :]) or [None])[0]
    if not unit:
        return None
    value = float(m[1])
    return round(value / 12, 2) if unit.startswith("month") else value


def max_age_years(text):
    """Upper end of a range: "36months-5years" -> 5, "4-12years" -> 12; "and up" has none."""
    t = str(text or "").lower()
    m = re.search(r"-\s*(\d+(?:\.\d+)?)\s*(months?|years?)", t)
    if not m:
        return None
    value = float(m[1])
    return round(value / 12, 2) if m[2].startswith("month") else value


def readable_age(text):
    """ "36months-15years" -> "36 months - 15 years"; "3yearsandup" -> "3 years and up"."""
    t = re.sub(r"(\d)(months?|years?)", r"\1 \2", str(text or ""))
    return re.sub(r"\s*-\s*", " - ", t.replace("andup", " and up")).strip() or None


def spec(text, key):
    """One field from the "Key: value|Key: value" Product Specification column."""
    m = re.search(r"(?:^|\|)\s*" + key + r"\s*:\s*([^|]+)", text or "", re.I)
    return m[1].strip() if m else None


def from_csv(path, toys=False):
    """Read the original CSV. By default keep the pinned IDs in source_slice.json;
    with toys=True select every Toys & Games row with an ASIN and one listed price."""
    selected = (
        None
        if toys
        else {r["id"] for r in json.loads((DATA / "source_slice.json").read_text())}
    )
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    frame.columns = [c.strip().lower().replace(" ", "_") for c in frame.columns]
    for r in frame.to_dict("records"):
        uid = r.get("uniq_id", r.get("unique_id", ""))
        if selected is not None and uid not in selected:
            continue
        # One listed price; the source sometimes repeats it ("$6.94 $ 6 . 94").
        amounts = {
            x.replace(" ", "")
            for x in re.findall(
                r"\$\s*([\d ]+(?:\.\s*\d\s*\d)?)", r.get("selling_price", "")
            )
        }
        if toys and not (
            r.get("category", "").startswith("Toys & Games")
            and len(amounts) == 1
            and "-" not in r.get("selling_price", "")
        ):
            continue
        url = r.get("product_url", r.get("url", ""))
        specs = r.get("product_specification", "")
        sku = re.search(r"/(?:dp|product)/([A-Z0-9]{10})", url) or re.search(
            r"ASIN\s*:\s*([A-Z0-9]{10})",
            specs + " " + r.get("technical_details", ""),
            re.I,
        )
        if not sku:
            continue
        features = re.sub(
            r"^Make sure this fits by entering your model number\.\s*\|?\s*",
            "",
            r.get("about_product", ""),
        )
        yield dict(
            id=uid,
            sku=sku[1],
            title=r["product_name"].strip(),
            category=r.get("category") or None,
            source_price=r.get("selling_price"),
            features=features[:600],
            model_number=r.get("model_number")
            or spec(specs, r"Item\s*model\s*number")
            or None,
            age=spec(specs, r"Manufacturer\s*recommended\s*age"),
            source_url="https://www.amazon.com/dp/" + sku[1],
        )


def document(r):
    """Text that represents a product for embedding: title, category path and features."""
    category = " / ".join(x.strip() for x in (r["category"] or "").split("|")[1:])
    return f"{r['title']}. {category}. {r['features']}"


def dense_enabled():
    return os.getenv("EMBED_BACKEND", "minilm").lower() != "lsa"


def build(csv_path=None, toys=False):
    raw = (
        list(from_csv(csv_path, toys))
        if csv_path
        else json.loads((DATA / "source_slice.json").read_text())
    )
    if csv_path and toys:
        # Pin the selection so anyone can rebuild the same catalog without the CSV.
        (DATA / "source_slice.json").write_text(
            json.dumps(raw, indent=1, ensure_ascii=False)
        )
    if not raw:
        raise ValueError(
            "No pinned source IDs found. Use the PromptCloud Amazon Product Dataset 2020."
        )
    rows = [normalize_row(r) for r in raw]
    assert len({r["id"] for r in rows}) == len(rows)
    pd.DataFrame(rows).to_parquet(DATA / "products.parquet", index=False)
    docs = [
        " ".join([r["title"]] * 3 + [r["features"], r["category"] or ""]) for r in rows
    ]
    # Cap the vocabulary so the saved LSA encoder stays small.
    tf = TfidfVectorizer(
        stop_words="english", ngram_range=(1, 2), sublinear_tf=True, max_features=20000
    )
    tfidf = tf.fit_transform(docs)
    svd = TruncatedSVD(n_components=min(100, len(rows) - 1), random_state=42)
    lsa = normalize(svd.fit_transform(tfidf)).astype("float32")
    dense = [None] * len(rows)
    model = None
    if dense_enabled():
        from embeddings import MODEL_NAME, encoder

        dense = list(encoder().encode([document(r) for r in rows]))
        model = MODEL_NAME
    db = sqlite3.connect(DATA / "catalog.sqlite")
    with db:
        db.execute("drop table if exists products")
        db.execute("drop table if exists meta")
        db.execute(
            "create table products(doc_id text primary key, record text, vector blob, dense blob)"
        )
        db.execute("create table meta(key text primary key, value text)")
        db.execute("insert into meta values ('dense_model', ?)", (model,))
        db.executemany(
            "insert into products values (?,?,?,?)",
            [
                (
                    r["doc_id"],
                    json.dumps(r),
                    v.tobytes(),
                    None if d is None else d.tobytes(),
                )
                for r, v, d in zip(rows, lsa, dense)
            ],
        )
    db.close()
    np.savez_compressed(
        DATA / "encoder.npz",
        idf=tf.idf_.astype("float32"),
        components=svd.components_.astype("float32"),
    )
    (DATA / "vocabulary.json").write_text(json.dumps(tf.vocabulary_, default=int))
    index.cache_clear()
    return len(rows)


@lru_cache(maxsize=1)
def index():
    with closing(sqlite3.connect(DATA / "catalog.sqlite")) as db:
        records = db.execute(
            "select record, vector, dense from products order by doc_id"
        ).fetchall()
    rows = [json.loads(x[0]) for x in records]
    vectors = np.stack([np.frombuffer(x[1], dtype="float32") for x in records])
    dense = (
        np.stack([np.frombuffer(x[2], dtype="float32") for x in records])
        if all(x[2] is not None for x in records)
        else None
    )
    with np.load(DATA / "encoder.npz") as enc:
        idf, components = enc["idf"], enc["components"]
    tf = TfidfVectorizer(
        stop_words="english",
        ngram_range=(1, 2),
        sublinear_tf=True,
        vocabulary=json.loads((DATA / "vocabulary.json").read_text()),
    )
    tf.idf_ = idf
    return rows, vectors, tf, components, dense


# Chosen on the development queries (evaluation/retrieval.py), not the held-out set.
# 0.45 on the 6,546-product catalog: real dev matches scored 0.50 or more, unrelated items 0.43 or less.
DENSE_MIN = 0.45
TITLE_MIN = 0.35  # dev: 400-piece jigsaw puzzles with long descriptions scored 0.445
RELATIVE_MIN = 0.7
MODES = ("keyword", "lsa", "v1", "dense", "hybrid")


def default_mode():
    return "hybrid" if dense_enabled() and index()[4] is not None else "v1"


def passes_filters(
    r,
    budget,
    inclusive,
    brand,
    required,
    piece_min,
    piece_max,
    min_price,
    exclude_brands,
    exclude_terms,
    child_age=None,
):
    # A child's age keeps only products whose manufacturer age range is known and includes it.
    if child_age is not None and (
        r.get("min_age_years") is None
        or r["min_age_years"] > child_age
        or (r.get("max_age_years") is not None and r["max_age_years"] < child_age)
    ):
        return False
    if (piece_min is not None or piece_max is not None) and (
        r.get("pieces") is None
        or (piece_min is not None and r["pieces"] < piece_min)
        or (piece_max is not None and r["pieces"] > piece_max)
    ):
        return False
    if (budget is not None or min_price is not None) and r["price"] is None:
        return False
    if budget is not None and (
        r["price"] > budget if inclusive else r["price"] >= budget
    ):
        return False
    if min_price is not None and r["price"] < min_price:
        return False
    if brand and (r["brand"] or "").casefold() != brand.casefold():
        return False
    title = r["title"].casefold()
    for b in exclude_brands or []:
        if (r["brand"] or "").casefold() == b.casefold() or title.startswith(
            b.casefold()
        ):
            return False
    for word in exclude_terms or []:
        if re.search(r"\b" + re.escape(word.casefold()), title):
            return False
    text = " ".join([r["title"], r["category"] or "", r["features"]]).lower()
    return all(
        re.search(r"\b" + re.escape(word.lower()) + r"\b", text)
        for word in (required or [])
    )


def search(
    query,
    budget=None,
    inclusive=False,
    brand=None,
    required=None,
    cheapest=False,
    limit=3,
    piece_min=None,
    piece_max=None,
    min_price=None,
    exclude_brands=None,
    exclude_terms=None,
    child_age=None,
    mode=None,
):
    rows, vectors, tf, projection, dense_vectors = index()
    mode = mode or default_mode()
    if mode not in MODES:
        raise ValueError("Unknown search mode")
    query_terms = tokens(query)
    if not query_terms:
        return []
    lsa_q = normalize(
        np.asarray(tf.transform([" ".join(sorted(query_terms))]) @ projection.T)
    )[0]
    lsa_scores = vectors @ lsa_q
    if mode in ("dense", "hybrid"):
        if dense_vectors is None:
            raise ValueError(
                "The index has no sentence embeddings. Rebuild with EMBED_BACKEND=minilm."
            )
        from embeddings import encoder

        dense_scores = dense_vectors @ encoder().encode([query])[0]
    found = []
    for i, r in enumerate(rows):
        if not passes_filters(
            r,
            budget,
            inclusive,
            brand,
            required,
            piece_min,
            piece_max,
            min_price,
            exclude_brands,
            exclude_terms,
            child_age,
        ):
            continue
        title_tokens = tokens(r["title"])
        other_tokens = tokens((r["category"] or "") + " " + r["features"])
        covered = query_terms.intersection(title_tokens | other_tokens)
        coverage = len(covered) / len(query_terms)
        lexical = (
            len(query_terms & title_tokens)
            + 0.5 * len((query_terms - title_tokens) & other_tokens)
        ) / len(query_terms)
        if mode == "keyword":
            keep, score = coverage >= 0.5, lexical
        elif mode == "lsa":
            keep, score = float(lsa_scores[i]) >= 0.3, float(lsa_scores[i])
        elif mode == "v1":
            # The first submitted version: LSA ranking behind a strict word-coverage gate.
            keep = bool(covered) and coverage >= (1.0 if len(query_terms) <= 3 else 0.8)
            score = 0.55 * float(lsa_scores[i]) + 0.45 * lexical
        elif mode == "dense":
            keep, score = float(dense_scores[i]) >= DENSE_MIN, float(dense_scores[i])
        else:
            semantic = float(dense_scores[i])
            # Feature-text coverage is too loose to admit a product among thousands. A title that
            # contains every query word is strong evidence, so it may pass with a lower similarity.
            title_match = query_terms <= title_tokens
            keep = semantic >= DENSE_MIN or (title_match and semantic >= TITLE_MIN)
            score = 0.65 * semantic + 0.35 * lexical
        if keep:
            found.append(
                {
                    **r,
                    "score": round(score, 4),
                    "_title_match": query_terms <= title_tokens,
                }
            )
    if found and mode in ("dense", "hybrid"):
        # When some titles contain every requested word, show only those: a "poodle plush"
        # request should not list a sloth as the runner-up.
        if mode == "hybrid" and any(r["_title_match"] for r in found):
            found = [r for r in found if r["_title_match"]]
        # Drop weak tail matches that only share a generic word with the request.
        top = max(r["score"] for r in found)
        found = [r for r in found if r["score"] >= RELATIVE_MIN * top]
    for r in found:
        r.pop("_title_match", None)
    if cheapest:
        found.sort(
            key=lambda r: (
                r["price"] if r["price"] is not None else float("inf"),
                -r["score"],
                r["doc_id"],
            )
        )
    else:
        found.sort(key=lambda r: (-r["score"], r["doc_id"]))
    return found[:limit]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--csv", type=Path)
    p.add_argument(
        "--toys", action="store_true", help="select all Toys & Games rows from --csv"
    )
    args = p.parse_args()
    print(f"Indexed {build(args.csv, args.toys)} private products.")
