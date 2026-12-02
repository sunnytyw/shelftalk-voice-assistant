"""Retail evidence from Brave, Shopify Predictive Search, or an explicitly paired search host."""

import hashlib, json, os, re, sqlite3, time, uuid
from pathlib import Path
from urllib.parse import urljoin, urlparse
import httpx
from settings import RUNS, now, save_json


def credible_url(url):
    p = urlparse(url or "")
    allowed = os.getenv(
        "WEB_DOMAINS",
        "auroragift.com,auroragift.ca,auroraworld.co.uk,springbok-puzzles.com,amazon.com,walmart.com,target.com",
    ).split(",")
    return (
        p.scheme == "https"
        and p.username is None
        and p.port in (None, 443)
        and any(
            p.hostname == d.strip() or (p.hostname or "").endswith("." + d.strip())
            for d in allowed
            if d.strip()
        )
    )


def retailer_detail(client, row, currency):
    """Verify a single-variant listing. Multi-variant prices remain unknown."""
    parsed = urlparse(row["url"])
    if parsed.hostname != "auroragift.com" or not re.fullmatch(
        r"/products/[a-zA-Z0-9_-]+/?", parsed.path
    ):
        return row
    try:
        response = client.get(
            "https://auroragift.com" + parsed.path.rstrip("/") + ".js"
        )
        response.raise_for_status()
        product = response.json()
        variants = product.get("variants", [])
        if len(variants) != 1:
            return row
        variant = variants[0]
        value = variant.get("price")
        return {
            **row,
            "sku": variant.get("sku"),
            "currency": currency,
            "price": (
                value / 100
                if currency == "USD" and isinstance(value, (float, int))
                else None
            ),
            "availability": (
                ("available" if variant["available"] else "unavailable")
                if isinstance(variant.get("available"), bool)
                else None
            ),
        }
    except (httpx.HTTPError, ValueError, KeyError):
        return row


def store_currency(client):
    try:
        response = client.get("https://auroragift.com/cart.js")
        response.raise_for_status()
        return response.json().get("currency")
    except (httpx.HTTPError, ValueError):
        return None


def retail_search(q):
    domain = "https://auroragift.com"
    # A storefront's product titles may omit a brand prefix and category suffix.
    short = re.sub(
        r"(?i)^aurora world |\b(?:sweet and softer|plush)\b|\b\d+(?:\.\d+)?[\"]", " ", q
    )
    with httpx.Client(timeout=12) as client:
        response = client.get(
            domain + "/search/suggest.json",
            params={
                "q": " ".join(short.split()) or q,
                "resources[type]": "product",
                "resources[limit]": 4,
                "resources[options][fields]": "title,variants.sku",
            },
        )
        response.raise_for_status()
        products = response.json()["resources"]["results"]["products"]
        currency = store_currency(client) if products else None
        rows = []
        for p in products:
            row = dict(
                title=p["title"],
                url=urljoin(domain, p["url"]),
                snippet=p["title"],
                price=None,
                currency=None,
                availability=None,
                sku=None,
            )
            rows.append(retailer_detail(client, row, currency))
        return rows


def brave_search(q):
    key = os.environ.get("BRAVE_SEARCH_API_KEY")
    if not key:
        raise RuntimeError("Brave Search requires BRAVE_SEARCH_API_KEY.")
    response = httpx.get(
        "https://api.search.brave.com/res/v1/web/search",
        params={"q": q, "count": 8, "country": "us"},
        headers={"X-Subscription-Token": key, "Accept": "application/json"},
        timeout=12,
    )
    response.raise_for_status()
    return [
        dict(
            title=r["title"],
            url=r["url"],
            snippet=re.sub("<[^>]+>", "", r.get("description", "")),
        )
        for r in response.json().get("web", {}).get("results", [])
    ]


def paired_search(query):
    # A trusted host with web search reads the public catalog query and writes a normalized response.
    # Use atomic rename for the response. Each request has its own random identifier.
    path = Path(os.environ["SHELF_SEARCH_INBOX"])
    path.mkdir(parents=True, exist_ok=True)
    ident = uuid.uuid4().hex
    request = path / (ident + ".request.json")
    response = path / (ident + ".response.json")
    tmp = path / (ident + ".tmp")
    save_json(tmp, {"id": ident, "query": query, "at": now()})
    tmp.replace(request)
    deadline = time.monotonic() + float(os.getenv("SHELF_SEARCH_TIMEOUT", "90"))
    while time.monotonic() < deadline:
        if response.exists():
            return json.loads(response.read_text())
        time.sleep(0.15)
    raise TimeoutError("Paired web search timed out.")


def normalized(rows):
    out = []
    for r in rows[:12]:
        if (
            not isinstance(r, dict)
            or not credible_url(r.get("url"))
            or not r.get("title")
        ):
            continue
        value = str(r.get("price", "")).strip().lstrip("$")
        price = (
            float(value)
            if re.fullmatch(r"\d+(?:\.\d{1,2})?", value) and r.get("currency") == "USD"
            else None
        )
        out.append(
            dict(
                title=str(r["title"])[:240],
                url=r["url"],
                snippet=str(r.get("snippet", ""))[:420],
                price=price,
                currency="USD" if price is not None else None,
                availability=(
                    r.get("availability")
                    if r.get("availability") in ("available", "unavailable")
                    else None
                ),
                sku=r.get("sku"),
            )
        )
    return out


def search_web(query):
    provider = os.getenv("WEB_PROVIDER", "retailer")
    if provider not in ("retailer", "brave", "paired"):
        raise ValueError("Unknown web provider")
    key = hashlib.sha256(
        (
            provider
            + "|"
            + os.getenv("WEB_DOMAINS", "")
            + "|"
            + query.casefold().strip()
        ).encode()
    ).hexdigest()
    db = sqlite3.connect(RUNS / "web-cache.sqlite", timeout=8, isolation_level=None)
    try:
        db.execute(
            "create table if not exists cache(key text primary key, at real, payload text)"
        )
        db.execute("create table if not exists requests(at real)")
        db.execute("begin immediate")
        t = time.time()
        cached = db.execute(
            "select payload from cache where key=? and at>?", (key, t - 180)
        ).fetchone()
        if cached:
            db.commit()
            return {**json.loads(cached[0]), "cache_hit": True}
        db.execute("delete from requests where at<?", (t - 60,))
        if db.execute("select count(*) from requests").fetchone()[0] >= 8:
            db.rollback()
            return dict(
                status="rate_limited",
                provider=provider,
                results=[],
                at=now(),
                cache_hit=False,
            )
        db.execute("insert into requests values (?)", (t,))
        db.commit()
        try:
            payload = {
                "retailer": retail_search,
                "brave": brave_search,
                "paired": paired_search,
            }[provider](query)
            rows = payload["results"] if provider == "paired" else payload
            observed_at = payload.get("observed_at") if provider == "paired" else None
            result = dict(
                status="ok",
                provider=provider,
                results=normalized(rows),
                at=observed_at or now(),
                cache_hit=False,
            )
            db.execute(
                "insert or replace into cache values(?,?,?)",
                (key, time.time(), json.dumps(result)),
            )
        except (RuntimeError, OSError, ValueError, KeyError, httpx.HTTPError) as exc:
            result = dict(
                status="unavailable",
                provider=provider,
                results=[],
                at=now(),
                cache_hit=False,
                error=type(exc).__name__,
            )
        return result
    finally:
        db.close()
