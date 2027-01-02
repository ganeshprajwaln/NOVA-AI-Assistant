from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import List

import requests

_RSS_FEEDS = {
    "tech": "https://hnrss.org/frontpage",
    "world": "https://feeds.bbci.co.uk/news/world/rss.xml",
    "science": "https://www.sciencedaily.com/rss/top/science.xml",
    "gaming": "https://www.ign.com/rss/articles/feed",
}

_CRYPTO_IDS = {
    "btc": "bitcoin",
    "bitcoin": "bitcoin",
    "eth": "ethereum",
    "ethereum": "ethereum",
    "sol": "solana",
    "solana": "solana",
    "doge": "dogecoin",
    "dogecoin": "dogecoin",
    "xrp": "ripple",
}


def get_news_headlines(topic: str = "tech", limit: int = 4) -> str:
    key = (topic or "tech").strip().lower()
    url = _RSS_FEEDS.get(key, _RSS_FEEDS["tech"])
    try:
        r = requests.get(url, headers={"User-Agent": "NOVA-Assistant/1.4"}, timeout=7.0)
        r.raise_for_status()
        root = ET.fromstring(r.content)
        titles: List[str] = []
        for item in root.findall(".//item/title"):
            t = (item.text or "").strip()
            if t:
                titles.append(t[:70])
            if len(titles) >= max(1, min(6, int(limit))):
                break
        if not titles:
            return f"No {key} headlines available right now."
        return f"Top {key} headlines: " + " | ".join(titles) + "."
    except Exception as exc:
        return f"Couldn't fetch news: {exc}"


def get_crypto_price(coin: str = "bitcoin", currency: str = "usd") -> str:
    q = (coin or "bitcoin").strip().lower()
    cid = _CRYPTO_IDS.get(q, q)
    cur = (currency or "usd").strip().lower()
    try:
        r = requests.get(
            "https://api.coingecko.com/api/v3/simple/price",
            params={"ids": cid, "vs_currencies": cur, "include_24hr_change": "true"},
            timeout=6.0,
        )
        r.raise_for_status()
        data = r.json()
        info = data.get(cid)
        if not isinstance(info, dict) or cur not in info:
            return f"Couldn't find price for '{coin}'."
        price = float(info[cur])
        chg = float(info.get(f"{cur}_24h_change") or 0.0)
        sign = "+" if chg >= 0 else ""
        return f"{cid.title()} is {price:,.2f} {cur.upper()} ({sign}{chg:.1f}% 24h)."
    except Exception as exc:
        return f"Crypto lookup failed: {exc}"


def get_stock_price(symbol: str) -> str:
    sym = (symbol or "").strip().upper()
    if not sym:
        return "Provide a ticker symbol like AAPL, NVDA, or TSLA."
    try:
        r = requests.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}",
            params={"interval": "1d", "range": "2d"},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=6.0,
        )
        r.raise_for_status()
        meta = ((r.json().get("chart") or {}).get("result") or [{}])[0].get("meta") or {}
        price = meta.get("regularMarketPrice")
        prev = meta.get("chartPreviousClose")
        cur = str(meta.get("currency") or "USD")
        if price is None:
            return f"Couldn't find stock quote for '{sym}'."
        chg_txt = ""
        if prev:
            pct = (float(price) - float(prev)) / float(prev) * 100.0
            chg_txt = f" ({'+' if pct >= 0 else ''}{pct:.1f}%)"
        return f"{sym} is {float(price):,.2f} {cur}{chg_txt}."
    except Exception as exc:
        return f"Stock lookup failed: {exc}"
