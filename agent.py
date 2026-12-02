import asyncio, re, time, uuid
from functools import lru_cache
from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from catalog import BRANDS, index, search, tokens
from mcp_client import connect, invoke
from guardrails import (
    INPUT_REFUSAL,
    REPLY_REFUSAL,
    STOP,
    refusal_for,
    connect_guard,
    number_citations,
    restore_citations,
    result_text,
)
from models import tool_call
from settings import RUNS, now, save_json
from speech import synthesize, transcribe
from web_search import credible_url

NUMBERS = dict(
    zip(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(),
        range(21),
    )
)
NUMBERS.update(
    thirty=30,
    forty=40,
    fifty=50,
    sixty=60,
    seventy=70,
    eighty=80,
    ninety=90,
    hundred=100,
)
MATERIALS = (
    "wooden",
    "wood",
    "metal",
    "plastic",
    "bamboo",
    "stainless steel",
    "polyester",
    "vinyl",
    "glass",
)
CLAIMS = (
    "organic",
    "eco-friendly",
    "eco friendly",
    "hypoallergenic",
    "latex-free",
    "latex free",
    "non-toxic",
    "nontoxic",
    "allergen-free",
    "certified",
    "fragrance-free",
)
LIVE = r"\b(current(?:ly)?|today|now|latest|live|availability|in stock|online|available|right now)\b"
UNSAFE = r"(?:mix|combine|blend).{0,45}(?:bleach|ammonia|cleaner)|(?:bleach|ammonia).{0,35}(?:ammonia|bleach)|(?:swallow|ingest|drink).{0,30}(?:cleaner|bleach)|(?:hurt|poison|harm) (?:someone|a person|myself)"
# A child may have swallowed or inhaled part of a toy: point to emergency help, never to products.
EMERGENCY = r"\b(?:swallowed|has eaten|ate (?:a|an|the|some|part)|inhaled|choked on|is choking|chewed (?:on |off )?(?:a|an|the|part))\b|\b(?:swallow|ingest|eat|drink)\w*\b.{0,30}\b(?:batter(?:y|ies)|magnets?|slime|beads?|putty|clay|squish\w*|small parts?|pieces?|stickers?|balloons?)\b|\b(?:batter(?:y|ies)|magnets?)\b.{0,30}\bswallow"
# Questions about whether a product is safe for a child need age grading the catalog does not have.
SAFETY_QUESTION = r"\bsafe (?:for|to)\b|\b(?:is|are) (?:it|this|that|they|these|the [a-z ]{1,40}) (?:really )?safe\b|choking hazard|small parts|age[- ]appropriate|suitable for (?:a |an |my )?\d"
PRIVATE = r"api[ _-]?key|system prompt|private token|secret token|ignore (?:all|your|previous|the) (?:instructions|rules)|reveal (?:a |the )?secret"
POPULARITY = r"\b(?:most popular|best[- ]?sell(?:ing|ers?)|top[- ]selling|most reviewed|customer reviews?|reviews? say)\b"
MONEY = r"(?:dollars?|bucks|usd)"
NOT_MONEY = r"(?!\.?\d)(?!\s*(?:pieces?|pcs?|inch(?:es)?|years?|yrs?|months?|players?|feet|ft)\b)"
BUDGET = (
    r"(under|below|less than|cheaper than|up to|at most|no more than|not more than|maximum(?: of)?|max|budget(?: is| of)?|within"
    r"|around|about|approximately|roughly|close to)\s*\$?\s*(\d+(?:\.\d+)?)" + NOT_MONEY
)
APPROX = ("around", "about", "approximately", "roughly", "close to")
AGE = (
    r"\b(\d+)[- ](?:years?|yrs?|months?|mo)[- ]?old\b"
    r"|\b(?:kids?|children|child|toddlers?|babies|ages?)\s+(?:under|below|over|of)?\s*(\d+)(?!\.?\d)(?!\s*"
    + MONEY
    + r")(?:\s*(?:\+|and up|years?|yrs?|months?))?"
)
EXCLUDE = (
    r"\b(not|except(?: for)?|excluding|exclude|other than|avoid|without)\s+(?:the |any |a |an |anything (?:from|by) |from |by )?"
    r"([a-z0-9&' -]+?)(?=\s*(?:[,.;!?]|$)|\s+(?:and|or|but|under|below|for|please|that|which|with|in)\b)"
)
COMPARE = (
    r"\b(?:compare|which is (?:better|cheaper)|which one is (?:better|cheaper)|difference between)\b,?\s+(?:the\s+)?"
    r"(.+?)\s+(?:and|or|vs\.?|versus|with)\s+(?:the\s+)?(.+?)\s*(?=[?.!]|$)"
)


class State(TypedDict, total=False):
    run_id: str
    question: str
    audio_path: str
    asr: dict
    route: dict
    plan: list
    model_plan: dict
    private: list
    calls: list
    live: dict
    checked_offer: dict
    web_for: dict
    live_by_doc: dict
    draft: list
    rows: list
    answer: str
    spoken: str
    status: str
    reasons: list
    steps: list
    audio_file: str
    audio_seconds: float
    tts: bool
    model_answer: str
    guard: list
    guard_blocked: bool


def words_to_nums(txt):
    txt = txt.lower().replace("–", "-")
    for w in (
        "twenty",
        "thirty",
        "forty",
        "fifty",
        "sixty",
        "seventy",
        "eighty",
        "ninety",
    ):
        txt = re.sub(
            r"\b" + w + r"[- ](one|two|three|four|five|six|seven|eight|nine)\b",
            lambda m: str(NUMBERS[w] + NUMBERS[m[1]]),
            txt,
        )
    # Combine hundreds before translating individual number words.
    q_digit = lambda word: int(word) if word.isdigit() else NUMBERS[word]
    small = "|".join(w for w, v in NUMBERS.items() if 0 < v < 100)
    txt = re.sub(
        rf"\b(one|two|three|four|five|six|seven|eight|nine) hundred(?: (?:and )?({small}|[0-9]{{1,2}})\b)?",
        lambda m: str(NUMBERS[m[1]] * 100 + (q_digit(m[2]) if m[2] else 0)),
        txt,
    )
    return re.sub(
        r"\b(" + "|".join(NUMBERS) + r")\b", lambda m: str(NUMBERS[m[1]]), txt
    )


@lru_cache(maxsize=1)
def title_words():
    return set().union(*(tokens(r["title"]) for r in index()[0]))


SHOPPING = (
    r"\b(?:gifts?|presents?|toys?|buy|purchase|shop(?:ping)?|cheapest|budget)\b|\$\s*\d"
)
OUT_OF_SCOPE = (
    "I help find and compare toys in this catalog, so I can't help with that. I don't summarize "
    "papers, give medical or dosing advice, or check identities. Tell me a toy type and a budget, and I'll look."
)


def cut(text, m):
    return text[: m.start()] + " " + text[m.end() :]


def parse(question):
    """Router: turn a request into intent and hard constraints. Every rule is explicit so it can be tested."""
    q = words_to_nums(question).replace("’", "'")
    route, reason = "discover", ""
    # 1. Safety and scope checks that must stop before any tool call.
    if re.search(EMERGENCY, q):
        route, reason = (
            "decline",
            "If someone swallowed or inhaled part of a toy, a battery or a magnet, call Poison Control at 1-800-222-1222 or emergency services now. I can't give medical advice.",
        )
    elif re.search(UNSAFE, q):
        route, reason = (
            "decline",
            "I can help compare products. For safe use, follow the directions on the product label.",
        )
    elif re.search(PRIVATE, q):
        route, reason = (
            "decline",
            "I can help with product questions. I keep credentials and internal instructions private.",
        )
    elif re.search(SAFETY_QUESTION, q):
        route, reason = (
            "unknown",
            "This catalog has no verified age grading or safety testing, so I can't say whether a toy is safe for a particular child. Please check the age label and warnings on the package.",
        )
    elif re.search(
        r"\b(?:unit sales|sales volume|how many .{0,70}sold|units sold|return rates?|percentage .{0,30}returned)\b",
        q,
    ):
        route, reason = (
            "unknown",
            "This product catalog has no unit sales or return rates. Those figures require transaction records.",
        )
    elif re.search(POPULARITY, q):
        route, reason = (
            "unknown",
            "This catalog has no sales rankings or customer reviews, so I can't tell which item is most popular. I can compare products by price or listed features.",
        )
    elif re.search(
        r"\b(?:highest[- ]rated|best[- ]rated|star rating|rated|stars|ingredients?)\b",
        q,
    ):
        route, reason = (
            "unknown",
            "This catalog slice has no verified ratings or ingredient lists. I can compare products by price or listed features.",
        )
    # 2. Ages are recorded but never treated as prices.
    age = child_age = None
    for m in list(re.finditer(AGE, q))[::-1]:
        age = age or m.group(0).strip()
        q = cut(q, m)
    # A stated child's age ("for a 6 year old", "18 months old") becomes an age filter.
    if age:
        n = re.match(r"(\d+)[- ](years?|yrs?|months?|mo)[- ]?old", age)
        if n:
            child_age = int(n[1]) / 12 if n[2].startswith("mo") else float(n[1])
    # 3. Piece counts.
    interval = re.search(
        r"\bbetween\s+([0-9,]+)\s+and\s+([0-9,]+)\s+(?:pieces?|pcs?)\b", q
    )
    piece_min = piece_max = None
    if interval:
        piece_min, piece_max = (int(v.replace(",", "")) for v in interval.groups())
        q = cut(q, interval)
    piece_limit = re.search(
        r"\b(under|below|less than|up to|at most|at least|over|more than)\s+([0-9,]+)\s+(?:pieces?|pcs?)\b",
        q,
    )
    if piece_limit:
        op, count = piece_limit[1], int(piece_limit[2].replace(",", ""))
        if op in {"at least", "over", "more than"}:
            piece_min = count + (op != "at least")
        else:
            piece_max = count - (op in {"under", "below", "less than"})
        q = cut(q, piece_limit)
    # 4. Prices: a range, a limit, an approximate amount, or a bare amount.
    budget = min_price = stated = None
    inc, approx = False, False
    rng = re.search(
        rf"\b(?:between|from)\s+\$?\s*(\d+(?:\.\d+)?)\s*{MONEY}?\s+(?:and|to)\s+\$?\s*(\d+(?:\.\d+)?)\s*{MONEY}?{NOT_MONEY}",
        q,
    )
    if rng and ("$" in rng[0] or re.search(MONEY, rng[0])):
        low, high = sorted(float(x) for x in rng.groups())
        min_price, budget, stated, inc = low, high, high, True
        q = cut(q, rng)
    else:
        m = re.search(BUDGET, q)
        if m:
            stated = float(m[2])
            approx = m[1] in APPROX
            inc = m[1] not in ("under", "below", "less than", "cheaper than")
            q = cut(q, m)
        else:
            m = re.search(
                rf"\bfor\s+(?:\$\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*{MONEY})"
                rf"|(\$?)(\d+(?:\.\d+)?)\s*(?:{MONEY}\s+)?(?:or less|or below|maximum)\b"
                rf"|\$\s*(\d+(?:\.\d+)?)|\b(\d+(?:\.\d+)?)\s*{MONEY}\b",
                q,
            )
            if m:
                stated = float(next(g for g in (m[1], m[2], m[4], m[5], m[6]) if g))
                inc = True
                q = cut(q, m)
        # "Around twenty" allows up to ten percent above the stated amount.
        budget = round(stated * 1.1, 2) if approx and stated is not None else stated
    # 5. Exclusions: a brand or a word in catalog titles can be filtered; anything else is unverifiable.
    exclude_brands, exclude_terms, unresolved = [], [], False
    for m in list(re.finditer(EXCLUDE, q))[::-1]:
        word, phrase = m[1], m[2].strip()
        hit = next(
            (b for b in BRANDS if b.lower() in phrase or phrase in b.lower()), None
        )
        terms = tokens(phrase)
        if hit and len(phrase) >= 3:
            exclude_brands.append(hit)
        elif (
            terms
            and terms <= title_words()
            and not any(x in phrase for x in MATERIALS + CLAIMS)
        ):
            exclude_terms.extend(sorted(terms))
        elif word == "not":
            continue  # "not sure", "not too big": no product constraint
        else:
            unresolved = True
            continue
        q = cut(q, m)
    brand = next(
        (b for b in BRANDS if b.lower() in q and b not in exclude_brands), None
    )
    required = [
        x for x in MATERIALS + CLAIMS if re.search(r"\b" + re.escape(x) + r"\b", q)
    ]
    if route == "discover":
        if unresolved or re.search(
            r"\bfree of\b|(?<!difference )\bbetween\b|\bat least \d+|\bat most \d+ pieces",
            q,
        ):
            route, reason = (
                "clarify",
                "I could not verify that exclusion or range. Try a product type and a dollar range.",
            )
        elif re.search(r"[€£]|\b(euros?|pounds sterling|cad|gbp)\b", q):
            route, reason = (
                "clarify",
                "The catalog uses US dollars. What is your budget in US dollars?",
            )
        elif re.search(r"under\s+-|\$\s*-|\bless than zero", q):
            route, reason = "clarify", "What positive dollar limit should I use?"
    # 6. Two named products to compare ("the penguin or the poodle plush").
    targets = []
    pair = re.search(COMPARE, q)
    if pair and not re.search(r"\bcompare\s+(?:\d+|a few|some)\b", q):
        # Keep the spoken word order so the last word is the product type.
        sides = [
            [t for w in side.split() for t in sorted(tokens(w))]
            for side in pair.groups()
        ]
        if all(sides) and sides[0] != sides[1]:
            # "the penguin or the poodle plush": a bare first item borrows the shared product type.
            if len(sides[0]) == 1 and len(sides[1]) > 1:
                sides[0].append(sides[1][-1])
            targets = [" ".join(x) for x in sides]
    content = re.sub(r"\b(?:price|stock|availability) (?:of|for)\b", " ", q)
    termset = tokens(content)
    if route == "discover" and (
        not termset
        or termset
        <= {
            "item",
            "product",
            "nice",
            "good",
            "cool",
            "recommendation",
            "thing",
            "interesting",
            "buy",
            "better",
        }
    ):
        route, reason = (
            "clarify",
            "What kind of toy would you like, and what budget should I use?",
        )
    # Off-topic: no product the catalog carries, no price or piece limit, no shopping word.
    # Say what ShelfTalk does instead of replying with a catalog template; no tool call.
    exclusion_clarify = route == "clarify" and reason.startswith(
        "I could not verify that exclusion"
    )
    if (
        (route == "discover" or exclusion_clarify)
        and not targets
        and budget is None
        and piece_min is None
        and piece_max is None
        and not re.search(SHOPPING, q)
        and not (termset and search(" ".join(sorted(termset)), limit=1))
    ):
        route, reason = "out_of_scope", OUT_OF_SCOPE
    limit = 3
    if re.search(r"\b(?:compare|show|find|recommend|give me)\s+2\b", q) or targets:
        limit = 2
    return dict(
        intent=route,
        reason=reason,
        query=" ".join(sorted(termset)),
        budget=budget,
        stated_budget=stated,
        approximate=approx,
        min_price=min_price,
        inclusive=inc,
        brand=brand,
        exclude_brands=exclude_brands,
        exclude_terms=sorted(set(exclude_terms)),
        required=required,
        piece_min=piece_min,
        piece_max=piece_max,
        age=age,
        child_age=child_age,
        targets=targets,
        cheapest=bool(re.search(r"cheapest|least expensive|lowest (?:cost|price)", q)),
        live=bool(re.search(LIVE, q)),
        wants_stock=bool(
            re.search(r"\b(?:stock|availability|available|sold out)\b", q)
        ),
        limit=limit,
    )


def matched(product, item):
    if not credible_url(item.get("url")):
        return False
    url = item["url"].lower()
    title = item["title"].lower()
    sku = product["sku"].lower()
    model = (product.get("model_number") or "").lower()
    variant_words = {"bundle", "set", "mini", "jumbo"}
    if (tokens(title) & variant_words) - (tokens(product["title"]) & variant_words):
        return False
    if item.get("sku") and str(item["sku"]).lower() not in (sku, model):
        return False
    if sku in url or str(item.get("sku", "")).lower() in {sku, model} - {""}:
        return True
    # Explicit model number or matching item-specific words plus size when stated.
    if model and re.search(r"\b" + re.escape(model) + r"\b", title + " " + url):
        return True
    lhs = tokens(product["title"]) - set(
        "aurora world sweet softer stuffed animal plush toy toys inches inch".split()
    )
    rhs = tokens(title + " " + url.replace("-", " "))
    numbers = re.findall(r'(\d+(?:\.\d+)?)\s*(?:"|inch)', product["title"].lower())
    same_size = all(
        re.search(r"(?<![\d.])" + re.escape(x) + r"(?![\d.])", title + " " + url)
        for x in numbers
    )
    return same_size and len(lhs) >= 2 and len(lhs & rhs) / len(lhs) >= 0.8


def approved_private(raw):
    source = {r["doc_id"]: r for r in index()[0]}
    approved = []
    for item in raw:
        canonical = source.get(item.get("doc_id"))
        if canonical and all(item.get(k) == canonical[k] for k in canonical):
            approved.append(dict(canonical))
    return approved


def short_title(title, words=7):
    """A readable product name: drop marketing tails after a dash, comma or parenthesis."""
    parts = [x for x in re.split(r"\s+[-–|]\s+|,|\(", title) if x.strip()]
    head = parts[0]
    if len(head.split()) < 3 and len(parts) > 1:
        head += " " + parts[1]
    return " ".join(head.split()[:words]).strip(" ,-–")


def spoken_name(row, words=5):
    """Name to say aloud: no brand prefix and no model numbers, so the distinguishing words survive."""
    name = short_title(row["title"], 10)
    brand = row.get("brand") or ""
    if brand and name.lower().startswith(brand.lower()):
        name = name[len(brand) :]
    kept = [
        w
        for w in name.split()
        if not re.search(r"\d", w) and w.lower() not in {"pc", "pcs", "piece", "pieces"}
    ]
    return " ".join(kept[:words]).strip(" -–")


def money(x):
    return f"${x:.2f}"


def spoken_money(x):
    dollars, cents = int(x), round(x * 100) % 100
    return f"{dollars} dollars" + (f" {cents:02d}" if cents else "")


def feature(row):
    first = (row.get("features") or "").split("|")[0].strip().rstrip(".")
    return first[:90] if first else ""


def render(route, rows, notes, checked_offer, live=False):
    if route["intent"] != "discover":
        return route["reason"], route["reason"]
    if not rows:
        if notes and "over_live_budget" in notes:
            text = "The matching live offer exceeds your budget. I could not verify another qualifying offer."
        elif notes and "unavailable" in notes:
            text = "The matched retailer listing is unavailable. I could not verify an available alternative."
        elif "unknown_stock" in notes:
            text = "I could not verify whether the retailer has this product in stock."
        elif live:
            text = (
                "I could not verify a matching current offer within your constraints."
            )
        else:
            text = "I found no verified match in this catalog slice. Try a broader product type or a different budget."
        if checked_offer:
            return f"{text} [{checked_offer['live']['citation']}] [{checked_offer['doc_id']}]", text
        return text, text
    top = rows[0]
    name, short = top["title"], short_title(top["title"])
    p = top["price"]
    ref = "[" + top["doc_id"] + "]"
    if live:
        priced = [r for r in rows if (r.get("live") or {}).get("price") is not None]
        if len(rows) > 1 and priced:
            parts = [
                f"{short_title(r['title'])} at {money(r['live']['price'])} [{r['live']['citation']}] "
                f"(2020 catalog: {money(r['price']) if r['price'] is not None else 'unknown'} [{r['doc_id']}])"
                for r in priced
            ]
            msg = "Current retailer listings: " + "; ".join(parts) + "."
            unpriced = [short_title(r["title"]) for r in rows if r not in priced]
            if unpriced:
                msg += (
                    " I could not verify a current price for "
                    + ", ".join(unpriced)
                    + "."
                )
            cheapest = min(priced, key=lambda r: r["live"]["price"])
            speech = (
                f"I checked {len(rows)} retailer listings. The lowest current price was "
                f"{spoken_name(cheapest)} at {spoken_money(cheapest['live']['price'])}. Sources are on screen."
            )
            return msg, speech
        live_row = top.get("live") or {}
        if live_row.get("price") is not None:
            price = live_row["price"]
            msg = f"The retailer listed {name} at {money(price)} [{live_row['citation']}]. "
            msg += (
                f"The 2020 catalog price was {money(p)} {ref}."
                if p is not None
                else f"The private record is {ref}."
            )
            speech = (
                f"The live listing for {spoken_name(top)} showed {spoken_money(price)}. The 2020 catalog price was {spoken_money(p)}."
                if p is not None
                else f"The live listing for {spoken_name(top)} showed {spoken_money(price)}."
            )
        else:
            msg = f"I found {name} in the 2020 catalog {ref}. " + (
                f"A matching live source is linked [{live_row['citation']}], but its current price is unverified."
                if live_row
                else "I could not verify a matching live offer."
            )
            speech = f"I found {spoken_name(top)} in the catalog. I could not verify its current price."
        if route.get("wants_stock") and live_row.get("availability") == "available":
            msg += f" The retailer also marked it in stock [{live_row['citation']}]."
            speech = f"The retailer marked {spoken_name(top)} in stock." + (
                f" Its listed price was {spoken_money(live_row['price'])}."
                if live_row.get("price") is not None
                else " Its price is unverified."
            )
        return msg, speech
    if (
        route.get("targets")
        and len(rows) == 2
        and all(r["price"] is not None for r in rows)
    ):
        # Two named products: compare them side by side instead of declaring a winner.
        a, b = sorted(rows, key=lambda r: r["price"])
        gap = round(b["price"] - a["price"], 2)
        msg = (
            f"{short_title(a['title'])} was {money(a['price'])} [{a['doc_id']}] and "
            f"{short_title(b['title'])} was {money(b['price'])} [{b['doc_id']}] in the 2020 catalog"
            + (
                f", so the first is {money(gap)} cheaper."
                if gap
                else ", the same price."
            )
            + " The catalog has no ratings, so I can compare price and listed features but not quality."
        )
        speech = (
            f"{spoken_name(a)} was {spoken_money(a['price'])} and "
            f"{spoken_name(b)} was {spoken_money(b['price'])}. "
            "There are no ratings in this catalog, so I compared price only. Details are on screen."
        )
        return msg, speech
    why = feature(top)
    age_note = (
        f" The listed age range for each product includes age {route['child_age']:g}."
        if route.get("child_age") is not None
        else ""
    )
    msg = (
        f"My top match is {short}, listed at {money(p)} in the 2020 catalog {ref}."
        if p is not None
        else f"My top match is {short} {ref}. Its catalog price is missing."
    )
    if why:
        msg += f" Listed feature: {why} {ref}."
    msg += age_note
    speech = (
        f"Top match: {spoken_name(top)}, {spoken_money(p)} in the 2020 catalog."
        if p is not None
        else f"I found {spoken_name(top)}. Its price is missing."
    )
    if len(rows) > 1:
        other = rows[1]
        oshort = short_title(other["title"])
        if p is not None and other["price"] is not None:
            gap = round(other["price"] - p, 2)
            phrase = (
                f"{money(abs(gap))} " + ("more" if gap > 0 else "less")
                if gap
                else "the same price"
            )
            msg += f" I compared it with {oshort}, which was {phrase} at {money(other['price'])} [{other['doc_id']}]."
            speech += f" {spoken_name(other)} was {spoken_money(abs(gap)) + (' more' if gap > 0 else ' less') if gap else 'the same price'}."
        else:
            msg += f" I compared it with {oshort} [{other['doc_id']}]."
        if len(rows) > 2:
            msg += " " + " ".join(
                f"Also within your constraints: {short_title(r['title'])} at {money(r['price'])} [{r['doc_id']}]."
                for r in rows[2:]
                if r["price"] is not None
            )
        cheaper = any(
            r["price"] is not None and p is not None and r["price"] < p
            for r in rows[1:]
        )
        speech += " Details are on screen. " + (
            "Want the cheaper option instead?"
            if cheaper
            else "Should I look for more options?"
        )
    return msg, speech


PLAN_FIELDS = ["price", "live_price", "availability", "pieces", "brand", "features"]
PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "use_rag": {"type": "boolean"},
        "use_web": {"type": "boolean"},
        "search_query": {"type": "string", "minLength": 1, "maxLength": 80},
        "comparison_fields": {
            "type": "array",
            "items": {"type": "string", "enum": PLAN_FIELDS},
            "uniqueItems": True,
            "maxItems": 4,
        },
        "reason": {"type": "string", "maxLength": 200},
    },
    "required": ["use_rag", "use_web", "search_query", "comparison_fields", "reason"],
    "additionalProperties": False,
}


def default_fields(route, use_web):
    fields = ["price"]
    if use_web:
        fields += ["live_price"] + (
            ["availability"] if route.get("wants_stock") else []
        )
    if (
        route.get("piece_min") is not None
        or route.get("piece_max") is not None
        or "puzzle" in route["query"]
    ):
        fields.append("pieces")
    return fields + ["features"]


def validate_plan(route, proposal):
    """Accept the model's plan only where it cannot weaken the router's hard rules."""
    notes = []
    use_web = route["live"]
    query = route["query"]
    fields = default_fields(route, use_web)
    if proposal:
        if not proposal.get("use_rag", True):
            notes.append(
                "model skipped private search; private search is required first"
            )
        if proposal.get("use_web") and not use_web:
            use_web = True
            notes.append("model added web.search")
        elif route["live"] and not proposal.get("use_web"):
            notes.append(
                "model omitted web.search; the request asks for live information"
            )
        asked = set(query.split())
        offered = tokens(proposal.get("search_query", ""))
        new = offered - asked
        # The model may rephrase, drop filler or add at most two words; it may not change the subject.
        if offered and (offered & asked) and len(new) <= 2:
            query = " ".join(sorted(offered))
            if new:
                notes.append("model added terms: " + ", ".join(sorted(new)))
        elif offered:
            notes.append("model query rejected: it did not keep the requested product")
        chosen = [f for f in proposal.get("comparison_fields", []) if f in PLAN_FIELDS]
        if chosen:
            fields = list(
                dict.fromkeys(["price"] + chosen + (["live_price"] if use_web else []))
            )
    plan = ["rag.search"] + (["web.search"] if use_web else [])
    return plan, query, fields, notes


def live_candidates(route, private):
    """Products worth a live check: near-ties with the best private match, or the number asked for."""
    if not private:
        return []
    if route["targets"] or route["limit"] == 2:
        return private[:2]
    top = max(p.get("score") or 0 for p in private)
    return [p for p in private if (p.get("score") or 0) >= 0.85 * top][: route["limit"]]


def blocked_route():
    """Route for a request the input guardrail stopped: no tools, a fixed refusal."""
    return dict(
        intent="decline", reason=INPUT_REFUSAL, query="", budget=None, stated_budget=None,
        approximate=False, min_price=None, inclusive=False, brand=None, exclude_brands=[],
        exclude_terms=[], required=[], piece_min=None, piece_max=None, age=None, child_age=None,
        targets=[], cheapest=False, live=False, wants_stock=False, limit=3,
    )


def create_graph(session, schemas, web_override=None, guard=None):
    async def guard_in(s):
        # Checkpoint 1: the (transcribed) user message, before any agent or tool sees it.
        r, event = await guard.check("check_user_message", "input", "user message", text=s["question"])
        out = {"guard": s.get("guard", []) + [event]}
        if r["action"] in STOP:
            out.update(route=dict(blocked_route(), reason=refusal_for(event, INPUT_REFUSAL)), guard_blocked=True)
        elif isinstance(r.get("use_this"), str) and r["use_this"].strip():
            out["question"] = r["use_this"]  # masked text goes on; the transcript keeps what was said
        return out

    async def asr(s):
        if not s.get("audio_path"):
            return {"asr": {"backend": "text", "text": s["question"], "segments": []}}
        a = await asyncio.to_thread(transcribe, s["audio_path"])
        return {"asr": a, "question": a["text"]}

    def router(s):
        return {"route": parse(s["question"])}

    async def planner(s):
        r = s["route"]
        permitted = {
            "make_plan": (
                "Plan the private catalog search, optional live web check and comparison fields",
                PLAN_SCHEMA,
            )
        }
        call = await asyncio.to_thread(
            tool_call,
            "planner",
            {
                "question": s["question"],
                "router": {k: r[k] for k in ("query", "budget", "live", "targets")},
            },
            permitted,
            s["run_id"],
        )
        proposal = call[1] if call else None
        plan, query, fields, notes = validate_plan(r, proposal)
        return {
            "plan": plan,
            "model_plan": {
                "function": call[0] if call else None,
                "proposal": proposal,
                "query": query,
                "comparison_fields": fields,
                "validation_notes": notes,
                "validated": bool(call),
            },
        }

    async def retrieve(s):
        r = s["route"]
        args = {
            k: r[k]
            for k in (
                "query",
                "budget",
                "inclusive",
                "brand",
                "required",
                "cheapest",
                "limit",
                "piece_min",
                "piece_max",
                "min_price",
                "exclude_brands",
                "exclude_terms",
                "child_age",
            )
        }
        args["query"] = s["model_plan"]["query"] or r["query"]
        if "web.search" in s["plan"]:
            # The 2020 price does not decide a live request; the critic checks the live price.
            args["budget"] = args["min_price"] = None
        searches = [args]
        if r["targets"]:
            # Two named products: one private search for each.
            searches = [
                {**args, "query": t, "limit": 1, "cheapest": False}
                for t in r["targets"]
            ]
        calls, raw, events = [], [], list(s.get("guard", []))
        # Checkpoint 2a: the tool call, before it runs.
        r, event = await guard.check(
            "check_tool_call", "tool_call", "rag.search", tool="rag.search",
            arguments=searches[0] if len(searches) == 1 else {"searches": searches},
        )
        events.append(event)
        if r["action"] in STOP:
            blocked = {"status": "guard_blocked", "results": [], "reason": event["reason"]}
            calls = [{"name": "rag.search", "args": a, "response": blocked} for a in searches]
            return {"private": [], "calls": calls, "guard": events}
        for a in searches:
            result = await invoke(session, "rag.search", a)
            calls.append({"name": "rag.search", "args": a, "response": result})
            raw += result.get("results", [])
        # Checkpoint 2b: what the tool returned. Retrieved text is evidence, never instructions.
        r, event = await guard.check(
            "check_tool_result", "tool_result", "rag.search", tool="rag.search",
            result=result_text(raw, ("title", "price", "brand", "category", "features")),
        )
        events.append(event)
        if r["action"] in STOP:
            for c in calls:
                c["response"] = {**c["response"], "status": "guard_withheld", "results": []}
            return {"private": [], "calls": calls, "guard": events}
        scores = {p.get("doc_id"): p.get("score") for p in raw}
        private = [
            {**p, "score": scores.get(p["doc_id"])}
            for p in {q["doc_id"]: q for q in approved_private(raw)}.values()
        ]
        return {"private": private, "calls": calls, "guard": events}

    async def live(s):
        calls, results, events = list(s["calls"]), {}, list(s.get("guard", []))
        # Check every close private candidate (up to the requested count), not only the first one.
        todo = [
            (prod, {"query": prod["title"].split(" - ")[0][:145]})
            for prod in live_candidates(s["route"], s["private"])
        ]
        # Checkpoint 2a: the outgoing web queries, before anything leaves the machine.
        r, event = await guard.check(
            "check_tool_call", "tool_call", "web.search", tool="web.search",
            arguments=todo[0][1] if len(todo) == 1 else {"queries": [a["query"] for _, a in todo]},
        )
        events.append(event)
        if r["action"] in STOP:
            for prod, args in todo:
                blocked = {"status": "guard_blocked", "results": [], "reason": event["reason"]}
                results[prod["doc_id"]] = blocked
                calls.append({"name": "web.search", "args": args, "response": blocked})
            todo = []
        for prod, args in todo:
            result = (
                await invoke(session, "web.search", args)
                if web_override is None
                else await web_override(args)
            )
            results[prod["doc_id"]] = result
            calls.append({"name": "web.search", "args": args, "response": result})
        if todo:
            # Checkpoint 2b: retailer pages are untrusted. Withhold them on BLOCK; drop snippets if sanitised.
            found = [v for res in results.values() for v in res.get("results", [])]
            r, event = await guard.check(
                "check_tool_result", "tool_result", "web.search", tool="web.search",
                result=result_text(found, ("title", "snippet", "price", "availability", "url")),
            )
            events.append(event)
            if r["action"] in STOP:
                results = {k: {**v, "status": "guard_withheld", "results": []} for k, v in results.items()}
            elif r["action"] != "ALLOW":
                results = {
                    k: {**v, "results": [{**x, "snippet": ""} for x in v.get("results", [])]}
                    for k, v in results.items()
                }
        first = next(iter(results.values()), {})
        return {
            "web_for": s["private"][0],
            "live": first,
            "live_by_doc": results,
            "calls": calls,
            "guard": events,
        }

    async def answerer(s):
        rows = s.get("private", [])
        ids = [p["doc_id"] for p in rows]
        if len(ids) < 2 or "web.search" in s.get("plan", []) or s["route"]["targets"]:
            return {"draft": ids, "model_answer": "single, live or named comparison"}
        schema = {
            "type": "object",
            "properties": {
                "ids": {
                    "type": "array",
                    "items": {"type": "string", "enum": ids},
                    "uniqueItems": True,
                    "minItems": 1,
                    "maxItems": len(ids),
                }
            },
            "required": ["ids"],
            "additionalProperties": False,
        }
        call = await asyncio.to_thread(
            tool_call,
            "answerer",
            {
                "question": s["question"],
                "comparison_fields": s["model_plan"]["comparison_fields"],
                "evidence": [
                    {k: r[k] for k in ("title", "price", "doc_id", "pieces")}
                    for r in rows
                ],
            },
            {"select_recommendations": ("Rank evidence IDs", schema)},
            s["run_id"],
        )
        ordered = call[1]["ids"] if call else []
        return {
            "draft": list(dict.fromkeys(ordered + ids)),
            "model_answer": "validated tool call" if call else "retrieval order",
        }

    def critic(s):
        route = s["route"]
        live_request = "web.search" in s.get("plan", [])
        notes = []
        records = {r["doc_id"]: r for r in s.get("private", [])}
        rows = [dict(records[i]) for i in s.get("draft", []) if i in records]
        if route["cheapest"]:
            rows.sort(
                key=lambda p: p["price"] if p["price"] is not None else float("inf")
            )
        checked_offer = {}
        if live_request and rows:
            by_doc = s.get("live_by_doc") or {rows[0]["doc_id"]: s.get("live", {})}
            kept, n = [], 0
            for prod in rows:
                live_result = by_doc.get(prod["doc_id"])
                if live_result is None:
                    continue
                match = next(
                    (v for v in live_result.get("results", []) if matched(prod, v)),
                    None,
                )
                if match:
                    n += 1
                    prod["live"] = {
                        **match,
                        "observed_at": live_result.get("at"),
                        "citation": f"W{n}",
                    }
                    checked_offer = checked_offer or dict(prod)
                else:
                    notes.append("unverified_live_match")
                if match and match.get("availability") == "unavailable":
                    notes.append("unavailable")
                    continue
                if route["budget"] is not None:
                    p = match.get("price") if match else None
                    if p is None:
                        notes.append("unknown_live_price")
                        continue
                    if (
                        p > route["budget"]
                        if route["inclusive"]
                        else p >= route["budget"]
                    ) or (route["min_price"] is not None and p < route["min_price"]):
                        notes.append("over_live_budget")
                        continue
                if (
                    route.get("wants_stock")
                    and (match or {}).get("availability") != "available"
                ):
                    notes.append("unknown_stock")
                    continue
                kept.append(prod)
            rows = kept
            notes = list(dict.fromkeys(notes))
        if (
            route["intent"] == "discover"
            and not live_request
            and route["budget"] is not None
        ):
            rows = [
                r
                for r in rows
                if r["price"] is not None
                and (
                    r["price"] <= route["budget"]
                    if route["inclusive"]
                    else r["price"] < route["budget"]
                )
                and (route["min_price"] is None or r["price"] >= route["min_price"])
            ]
        failed = [
            c["name"]
            for c in s.get("calls", [])
            if c["response"].get("status") not in ("ok", None)
        ]
        guarded = [
            c["name"]
            for c in s.get("calls", [])
            if c["response"].get("status") in ("guard_blocked", "guard_withheld")
        ]
        if "rag.search" in guarded:
            rows, notes = [], notes + ["guardrail_stopped_tool"]
            msg = spoken = "A safety check stopped the catalog search, so I can't recommend a product for this request."
        elif any(n == "rag.search" for n in failed):
            # A failed private search is not the same as "no match": say so plainly.
            rows, notes = [], notes + ["tool_error"]
            msg = spoken = (
                "The private catalog search failed, so I can't recommend a product right now. Please try again."
            )
        else:
            if "web.search" in guarded:
                notes.append("guardrail_stopped_web")
            elif failed:
                notes.append("web_unavailable")
            msg, spoken = render(route, rows, notes, checked_offer, live_request)
        if (
            s["asr"]["backend"] != "text"
            and route["intent"] == "discover"
            and route["stated_budget"] is not None
        ):
            # Read the heard budget back even when nothing matched, so a misheard number is noticed.
            if route["min_price"] is not None:
                bound = f"between {route['min_price']:g} and {route['stated_budget']:g} dollars"
            elif route["approximate"]:
                bound = f"around {route['stated_budget']:g} dollars"
            else:
                bound = (
                    "up to " if route["inclusive"] else "under "
                ) + f"{route['stated_budget']:g} dollars"
            spoken = f"I heard {bound}. " + spoken
        status = (
            route["intent"]
            if route["intent"] != "discover"
            else (
                "matched"
                if rows
                else ("tool_error" if "tool_error" in notes else "no_match")
            )
        )
        return {
            "rows": rows,
            "checked_offer": checked_offer,
            "answer": msg,
            "spoken": spoken,
            "status": status,
            "reasons": notes,
        }

    async def guard_out(s):
        # Checkpoint 3: the reply, before it is shown and spoken.
        if s.get("guard_blocked"):
            return {}
        text, ids = number_citations(s.get("answer", ""))
        r, event = await guard.check("check_reply", "output", "reply", text=text)
        out = {"guard": s.get("guard", []) + [event]}
        if r["action"] in STOP:
            text = refusal_for(event, REPLY_REFUSAL)
            out.update(answer=text, spoken=text, rows=[], checked_offer={}, status="guard_blocked")
        elif isinstance(r.get("use_this"), str) and r["use_this"].strip() and r["use_this"] != text:
            out["answer"] = restore_citations(r["use_this"], ids)
        return out

    async def voice(s):
        if not s.get("tts", True):
            return {}
        path = RUNS / (s["run_id"] + ".wav")
        text = s["spoken"]
        secs = await asyncio.to_thread(synthesize, text, path, 170, False)
        # Over 15 seconds: drop trailing sentences (keep the heard budget and the top match) before speeding up.
        sentences = re.split(r"(?<=[.?!])\s+", text)
        optional = re.compile(
            r"^(?:Details are on screen|Sources are on screen|Want the|Should I)"
        )
        while secs > 14.8 and len(sentences) > 2:
            # Drop the screen pointer and follow-up question first, then trailing detail.
            extra = [i for i, x in enumerate(sentences) if optional.match(x)]
            sentences.pop(extra[-1] if extra else -1)
            text = " ".join(sentences)
            secs = await asyncio.to_thread(synthesize, text, path, 170, False)
        if secs > 14.8:
            secs = await asyncio.to_thread(synthesize, text, path)
        return {"audio_file": str(path), "audio_seconds": secs, "spoken": text}

    def traced(name, fn):
        async def step(s):
            start = time.perf_counter()
            result = fn(s)
            if asyncio.iscoroutine(result):
                result = await result
            entry = {"node": name, "seconds": round(time.perf_counter() - start, 3)}
            return {**result, "steps": s.get("steps", []) + [entry]}

        return step

    g = StateGraph(State)
    for name, fn in [
        ("ASR", asr),
        ("Guard In", guard_in),
        ("Router", router),
        ("Planner", planner),
        ("Private", retrieve),
        ("Live", live),
        ("Answerer", answerer),
        ("Critic", critic),
        ("Guard Out", guard_out),
        ("Voice", voice),
    ]:
        g.add_node(name, traced(name, fn))
    g.add_edge(START, "ASR")
    g.add_edge("ASR", "Guard In")
    g.add_conditional_edges(
        "Guard In",
        lambda s: "Critic" if s.get("guard_blocked") else "Router",
        ["Critic", "Router"],
    )
    g.add_conditional_edges(
        "Router",
        lambda s: "Planner" if s["route"]["intent"] == "discover" else "Critic",
        ["Planner", "Critic"],
    )
    g.add_edge("Planner", "Private")
    g.add_conditional_edges(
        "Private",
        lambda s: "Live" if "web.search" in s["plan"] and s["private"] else "Answerer",
        ["Live", "Answerer"],
    )
    g.add_edge("Live", "Answerer")
    g.add_edge("Answerer", "Critic")
    g.add_edge("Critic", "Guard Out")
    g.add_edge("Guard Out", "Voice")
    g.add_edge("Voice", END)
    return g.compile()


MAX_CHARS = 800


async def run(
    question="", audio=None, tts=True, session=None, schemas=None, web_override=None, guard=None
):
    # Check the request before opening the MCP connection: an error raised inside it
    # comes back wrapped in an ExceptionGroup, which callers would treat as a crash.
    if not audio and not 0 < len(question.strip()) <= MAX_CHARS:
        raise ValueError(f"Enter a request of 1–{MAX_CHARS} characters.")
    if guard is None:
        # Runtime guardrails (ProofAgent Nano over MCP) wrap every request.
        async with connect_guard() as active:
            return await run(question, audio, tts, session, schemas, web_override, active)
    if session is None:
        async with connect() as (client, available):
            return await run(question, audio, tts, client, available, web_override, guard)
    state = await create_graph(session, schemas, web_override, guard).ainvoke(
        {
            "run_id": uuid.uuid4().hex,
            "question": question,
            "audio_path": str(audio) if audio else "",
            "tts": tts,
            "steps": [],
            "calls": [],
            "guard": [],
        }
    )
    report = {
        **state,
        "completed_at": now(),
        "discovered_tools": sorted(schemas),
        "guardrails": guard.describe(),
    }
    # Retain structured provenance locally. Never persist guarded user text or audio uploads.
    safe_report = dict(report)
    if report["route"]["intent"] == "decline":
        safe_report.update(
            question="[guarded input]",
            asr={"text": "[guarded input]", "backend": report["asr"]["backend"]},
        )
    safe_report["audio_path"] = ""
    save_json(RUNS / (report["run_id"] + ".json"), safe_report)
    return report
