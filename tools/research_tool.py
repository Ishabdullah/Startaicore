#!/usr/bin/env python3
"""
Startaicore Research Tool
==========================
Provides free, no-API-key internet research capabilities:

  - DuckDuckGo Instant Answers (general search)
  - Yahoo Finance (stock prices, company info)
  - Wikipedia (summaries)
  - RSS news feeds (Yahoo Finance, Google News)
  - Web page text extraction (BeautifulSoup)
  - SBA.gov / SCORE.org resource lookup

All results are cached to avoid hammering APIs (cache_seconds from config).
Used by Director agent to ground mission briefs in real market data.
"""

import os
import sys
import json
import time
import hashlib
import argparse
from pathlib import Path
from datetime import datetime, timedelta
from urllib.parse import quote_plus, urlencode
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError
import xml.etree.ElementTree as ET

# Optional imports with graceful fallback
try:
    from bs4 import BeautifulSoup
    BS4_AVAILABLE = True
except ImportError:
    BS4_AVAILABLE = False

# ── Config ────────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent.parent.resolve()
CACHE_DIR = BASE_DIR / "research" / "cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Linux; Android 14; SM-S928B) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Mobile Safari/537.36"
    ),
    "Accept": "application/json, text/html, */*"
}

DEFAULT_TIMEOUT = 15
DEFAULT_CACHE_SECS = 3600  # 1 hour

# ── Cache ─────────────────────────────────────────────────────────────────────
def _cache_key(query_type, query):
    raw = f"{query_type}::{query}"
    return hashlib.md5(raw.encode()).hexdigest()

def _cache_get(query_type, query, cache_secs=DEFAULT_CACHE_SECS):
    key = _cache_key(query_type, query)
    path = CACHE_DIR / f"{key}.json"
    if path.exists():
        data = json.loads(path.read_text())
        age = time.time() - data.get("_cached_at", 0)
        if age < cache_secs:
            return data.get("result")
    return None

def _cache_set(query_type, query, result):
    key = _cache_key(query_type, query)
    path = CACHE_DIR / f"{key}.json"
    path.write_text(json.dumps({"_cached_at": time.time(), "result": result}))

def _fetch(url, headers=None, timeout=DEFAULT_TIMEOUT):
    """Fetch URL, return (status, text) tuple."""
    try:
        req = Request(url, headers=headers or HEADERS)
        with urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except HTTPError as e:
        return e.code, str(e)
    except URLError as e:
        return 0, str(e)
    except Exception as e:
        return 0, str(e)

# ── DuckDuckGo Instant Answer ────────────────────────────────────────────────
def search_ddg(query, max_results=5, cache=True):
    """
    DuckDuckGo Instant Answer API — free, no API key required.
    Returns abstract summary + related topics.
    """
    if cache:
        cached = _cache_get("ddg", query)
        if cached:
            return cached

    url = (
        "https://api.duckduckgo.com/?"
        + urlencode({"q": query, "format": "json", "no_html": "1",
                     "skip_disambig": "1", "no_redirect": "1"})
    )
    status, text = _fetch(url)
    if status != 200:
        return {"error": f"DDG API returned {status}", "query": query, "results": []}

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {"error": "JSON parse failed", "query": query, "results": []}

    results = []

    # Abstract (main summary)
    abstract = data.get("Abstract", "")
    if abstract:
        results.append({
            "type": "abstract",
            "title": data.get("Heading", query),
            "summary": abstract,
            "url": data.get("AbstractURL", ""),
            "source": data.get("AbstractSource", "")
        })

    # Related topics
    for topic in data.get("RelatedTopics", [])[:max_results]:
        if isinstance(topic, dict) and topic.get("Text"):
            results.append({
                "type": "related",
                "summary": topic["Text"][:300],
                "url": topic.get("FirstURL", "")
            })

    # Answer (instant answer)
    answer = data.get("Answer", "")
    if answer:
        results.insert(0, {
            "type": "instant_answer",
            "summary": answer,
            "source": data.get("AnswerType", "")
        })

    out = {
        "query": query,
        "results": results,
        "result_count": len(results),
        "source": "DuckDuckGo Instant Answer API"
    }

    if cache:
        _cache_set("ddg", query, out)
    return out

# ── Yahoo Finance ─────────────────────────────────────────────────────────────
def get_stock(ticker, cache=True):
    """
    Get stock data from Yahoo Finance.
    Returns price, change, volume, market cap, company name.
    """
    ticker = ticker.upper().strip()
    if cache:
        cached = _cache_get("stock", ticker, cache_secs=300)  # 5 min for stocks
        if cached:
            return cached

    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval=1d&range=1d"
    status, text = _fetch(url)
    if status != 200:
        return {"error": f"Yahoo Finance returned {status}", "ticker": ticker}

    try:
        data = json.loads(text)
        meta = data["chart"]["result"][0]["meta"]
        indicators = data["chart"]["result"][0].get("indicators", {})
        quote = indicators.get("quote", [{}])[0]

        close = quote.get("close", [None])[-1] or meta.get("regularMarketPrice")
        prev  = meta.get("previousClose", meta.get("chartPreviousClose"))
        change_pct = ((close - prev) / prev * 100) if close and prev else None

        out = {
            "ticker": ticker,
            "name": meta.get("longName", meta.get("shortName", ticker)),
            "price": round(close, 2) if close else None,
            "previous_close": round(prev, 2) if prev else None,
            "change_pct": round(change_pct, 2) if change_pct else None,
            "currency": meta.get("currency", "USD"),
            "exchange": meta.get("exchangeName", ""),
            "market_cap": meta.get("marketCap"),
            "52w_high": meta.get("fiftyTwoWeekHigh"),
            "52w_low": meta.get("fiftyTwoWeekLow"),
            "source": "Yahoo Finance",
            "fetched_at": datetime.now().isoformat()
        }
    except (KeyError, IndexError, TypeError) as e:
        out = {"error": str(e), "ticker": ticker, "raw_preview": text[:300]}

    if cache:
        _cache_set("stock", ticker, out)
    return out

# ── Wikipedia ─────────────────────────────────────────────────────────────────
def get_wiki(topic, cache=True):
    """
    Wikipedia REST API summary endpoint.
    Returns title, extract (plain text), and URL.
    """
    if cache:
        cached = _cache_get("wiki", topic)
        if cached:
            return cached

    slug = topic.replace(" ", "_")
    url  = f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote_plus(slug)}"
    status, text = _fetch(url)
    if status != 200:
        return {"error": f"Wikipedia returned {status}", "topic": topic}

    try:
        data = json.loads(text)
        out = {
            "topic": topic,
            "title": data.get("title", topic),
            "summary": data.get("extract", "")[:1000],
            "url": data.get("content_urls", {}).get("desktop", {}).get("page", ""),
            "source": "Wikipedia",
            "last_modified": data.get("timestamp", "")
        }
    except json.JSONDecodeError as e:
        out = {"error": str(e), "topic": topic}

    if cache:
        _cache_set("wiki", topic, out)
    return out

# ── RSS News ──────────────────────────────────────────────────────────────────
def get_news(topic="business", max_items=5, cache=True):
    """
    Fetch news via Yahoo Finance RSS feed or Google News RSS.
    Returns headlines + links.
    """
    if cache:
        cached = _cache_get("news", topic, cache_secs=1800)  # 30 min for news
        if cached:
            return cached

    # Yahoo Finance topic headlines
    feeds = {
        "business":    "https://feeds.finance.yahoo.com/rss/2.0/headline?s=&region=US&lang=en-US",
        "tech":        "https://feeds.finance.yahoo.com/rss/2.0/headline?s=AAPL,GOOGL,MSFT&region=US",
        "real_estate": "https://feeds.finance.yahoo.com/rss/2.0/headline?s=ZG,RDFN,OPEN&region=US",
        "crypto":      "https://feeds.finance.yahoo.com/rss/2.0/headline?s=BTC-USD,ETH-USD&region=US",
    }
    feed_url = feeds.get(topic.lower(), feeds["business"])

    status, text = _fetch(feed_url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; RSS reader)"
    })

    if status != 200:
        return {"error": f"RSS feed returned {status}", "topic": topic, "items": []}

    try:
        root = ET.fromstring(text)
        items = []
        for item in root.findall(".//item")[:max_items]:
            title = item.findtext("title", "").strip()
            link  = item.findtext("link", "").strip()
            date  = item.findtext("pubDate", "").strip()
            desc  = item.findtext("description", "").strip()[:200]
            items.append({"title": title, "link": link, "date": date, "summary": desc})

        out = {
            "topic": topic,
            "items": items,
            "count": len(items),
            "source": "Yahoo Finance RSS",
            "fetched_at": datetime.now().isoformat()
        }
    except ET.ParseError as e:
        out = {"error": str(e), "topic": topic, "items": []}

    if cache:
        _cache_set("news", topic, out)
    return out

# ── Web Page Text Extraction ──────────────────────────────────────────────────
def fetch_page_text(url, max_chars=3000, cache=True):
    """
    Fetch a URL and extract readable text (requires BeautifulSoup4).
    Falls back to raw text extraction if BS4 not installed.
    """
    if cache:
        cached = _cache_get("page", url)
        if cached:
            return cached

    status, html = _fetch(url)
    if status != 200:
        return {"error": f"HTTP {status}", "url": url, "text": ""}

    if BS4_AVAILABLE:
        soup = BeautifulSoup(html, "html.parser")
        # Remove scripts and styles
        for tag in soup(["script", "style", "nav", "footer", "header"]):
            tag.decompose()
        text = soup.get_text(separator=" ", strip=True)
    else:
        # Basic tag stripping without BS4
        import re
        text = re.sub(r"<[^>]+>", " ", html)
        text = re.sub(r"\s+", " ", text).strip()

    text = text[:max_chars]
    out = {"url": url, "text": text, "chars": len(text), "bs4_used": BS4_AVAILABLE}

    if cache:
        _cache_set("page", url, out)
    return out

# ── Market Data Aggregator ────────────────────────────────────────────────────
def market_summary(sector=None):
    """
    Get a summary of key market indicators.
    """
    tickers = {
        "market":      ["^GSPC", "^DJI", "^IXIC"],   # S&P500, Dow, Nasdaq
        "tech":        ["AAPL", "MSFT", "GOOGL"],
        "real_estate": ["VNQ", "ZG", "RDFN"],
        "crypto":      ["BTC-USD", "ETH-USD"],
        "retail":      ["AMZN", "WMT", "TGT"],
    }
    picks = tickers.get(sector, tickers["market"]) if sector else tickers["market"]
    results = []
    for ticker in picks:
        data = get_stock(ticker)
        if "error" not in data:
            results.append({
                "ticker": data["ticker"],
                "name":   data.get("name", ticker),
                "price":  data.get("price"),
                "change": data.get("change_pct")
            })
    return {"sector": sector or "market", "data": results, "source": "Yahoo Finance"}

# ── Dispatch (used by Director) ───────────────────────────────────────────────
def research(query_type, query, **kwargs):
    """
    Unified research dispatcher.
    Called by Director with: [RESEARCH: type query]

    Types:
      search    → DuckDuckGo
      stock     → Yahoo Finance single ticker
      wiki      → Wikipedia summary
      news      → RSS news feed
      page      → Fetch URL text
      market    → Market sector summary
    """
    qt = query_type.lower().strip()
    if qt in ("search", "ddg"):
        return search_ddg(query, **kwargs)
    elif qt in ("stock", "ticker", "finance"):
        return get_stock(query, **kwargs)
    elif qt in ("wiki", "wikipedia"):
        return get_wiki(query, **kwargs)
    elif qt in ("news", "headlines"):
        return get_news(query, **kwargs)
    elif qt in ("page", "url", "fetch"):
        return fetch_page_text(query, **kwargs)
    elif qt in ("market", "sector"):
        return market_summary(query if query else None)
    else:
        # Default: try DuckDuckGo
        return search_ddg(f"{query_type} {query}", **kwargs)

def format_for_llm(result, max_chars=1500):
    """Format research result as readable text for LLM context injection."""
    if not result or "error" in result:
        return f"[Research Error: {result.get('error', 'unknown') if result else 'no result'}]"

    lines = [f"[RESEARCH RESULT — {result.get('source', 'Web')}]"]

    if "items" in result:   # News
        for item in result.get("items", []):
            lines.append(f"• {item['title']} — {item.get('date', '')}")
            if item.get("summary"):
                lines.append(f"  {item['summary'][:150]}")
    elif "results" in result:  # DDG
        for r in result.get("results", [])[:3]:
            lines.append(f"• {r.get('title', '')} — {r.get('summary', '')[:250]}")
            if r.get("url"):
                lines.append(f"  Source: {r['url']}")
    elif "price" in result:  # Stock
        lines.append(
            f"{result.get('name', result['ticker'])} ({result['ticker']}): "
            f"${result['price']} ({result.get('change_pct', 'N/A')}% today)"
        )
    elif "summary" in result:  # Wiki
        lines.append(result["summary"][:600])
    elif "text" in result:  # Page
        lines.append(result["text"][:600])
    elif "data" in result:  # Market
        for d in result["data"]:
            lines.append(f"{d['name']} ({d['ticker']}): ${d.get('price', 'N/A')} {d.get('change', '')}%")

    text = "\n".join(lines)
    return text[:max_chars]

# ── CLI ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Startaicore Research Tool")
    sub = parser.add_subparsers(dest="cmd")

    s = sub.add_parser("search", help="DuckDuckGo search")
    s.add_argument("query")

    st = sub.add_parser("stock", help="Yahoo Finance stock data")
    st.add_argument("ticker")

    w = sub.add_parser("wiki", help="Wikipedia summary")
    w.add_argument("topic")

    n = sub.add_parser("news", help="RSS news")
    n.add_argument("topic", nargs="?", default="business")

    m = sub.add_parser("market", help="Market sector summary")
    m.add_argument("sector", nargs="?", default="market")

    p = sub.add_parser("page", help="Fetch web page text")
    p.add_argument("url")

    args = parser.parse_args()

    if args.cmd == "search":
        r = search_ddg(args.query)
    elif args.cmd == "stock":
        r = get_stock(args.ticker)
    elif args.cmd == "wiki":
        r = get_wiki(args.topic)
    elif args.cmd == "news":
        r = get_news(args.topic)
    elif args.cmd == "market":
        r = market_summary(args.sector)
    elif args.cmd == "page":
        r = fetch_page_text(args.url)
    else:
        parser.print_help()
        sys.exit(0)

    # Pretty print
    print(format_for_llm(r))
    print("\n--- Raw JSON ---")
    print(json.dumps(r, indent=2)[:2000])
