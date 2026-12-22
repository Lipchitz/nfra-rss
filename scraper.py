#!/usr/bin/env python3
"""Generate an RSS feed for NFRA Shandong / Qingdao administrative-licensing notices.

Uses the NFRA website's public JSON API directly (no browser automation):
- List:  /cbircweb/DocInfo/SelectDocByItemIdAndChild?itemId=...&currentPage=1&pageSize=...
- Full text: /cbircweb/static/doc/{docId}/getDocById  (field: data.docClob, HTML)

Standard library only, so GitHub Actions needs no pip installs.
"""

import html
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from html.parser import HTMLParser
from xml.sax.saxutils import escape

BASE = "https://www.nfra.gov.cn"
TZ_CN = timezone(timedelta(hours=8))
MAX_ITEMS_PER_CATEGORY = 15
MAX_ITEMS_TOTAL = 60

# Parent categories: Shandong 行政许可 = 1273, Qingdao 行政许可 = 1755.
# The API returns documents only for leaf categories, so list the children.
SOURCES = [
    {
        "branch": "shandong",
        "label": "山东监管局",
        "categories": [
            (1292, "监管局本级行政许可批复"),
            (1293, "监管分局本级行政许可批复"),
            (4322, "监管支局本级行政许可批复"),
        ],
    },
    {
        "branch": "qingdao",
        "label": "青岛监管局",
        "categories": [
            (1774, "监管局本级行政许可批复"),
            (1775, "监管分局本级行政许可批复"),
            (4362, "监管支局本级行政许可批复"),
        ],
    },
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.nfra.gov.cn/nfra/",
}


def fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


class TextExtractor(HTMLParser):
    """Extract readable text from the Word-exported HTML in docClob."""

    SKIP = {"script", "style", "head", "xml"}
    BLOCK = {"p", "div", "tr", "br", "li", "h1", "h2", "h3", "h4"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip_depth += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip_depth:
            self._skip_depth -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip_depth:
            self.parts.append(data)

    def text(self) -> str:
        raw = "".join(self.parts)
        lines = []
        for ln in raw.splitlines():
            ln = re.sub(r"[ \t\u3000]+", "", ln).strip()
            if ln:
                lines.append(ln)
        return "\n".join(lines)


def html_to_text(doc_html: str) -> str:
    if not doc_html:
        return ""
    doc_html = re.sub(r"<!--\[if.*?<!\[endif\]-->", "", doc_html, flags=re.S)
    parser = TextExtractor()
    try:
        parser.feed(doc_html)
        return parser.text()
    except Exception:
        return re.sub(r"<[^>]+>", " ", html.unescape(doc_html)).strip()


def parse_date(text: str) -> datetime:
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text.strip(), fmt).replace(tzinfo=TZ_CN)
        except (ValueError, AttributeError):
            continue
    return datetime.now(TZ_CN)


def scrape_category(branch: str, label: str, item_id: int, category: str) -> list:
    url = (
        f"{BASE}/cbircweb/DocInfo/SelectDocByItemIdAndChild"
        f"?itemId={item_id}&currentPage=1&pageSize={MAX_ITEMS_PER_CATEGORY}"
    )
    print(f"Fetching {label} / {category} (itemId={item_id})")
    data = fetch_json(url)
    rows = (data.get("data") or {}).get("rows") or []
    items = []
    for row in rows:
        doc_id = row["docId"]
        title = re.sub(r"\s+", "", row.get("docTitle") or "")
        link = f"{BASE}/nfra/#/branch/article/{item_id}/{doc_id}/{branch}"
        content = ""
        try:
            doc = fetch_json(f"{BASE}/cbircweb/static/doc/{doc_id}/getDocById")
            content = html_to_text((doc.get("data") or {}).get("docClob") or "")
        except Exception as e:
            print(f"  full text failed for doc {doc_id}: {e}", file=sys.stderr)
        if not content:
            content = f"全文抓取失败，请点击原文链接查看：{link}"
        items.append(
            {
                "title": f"[{label}] {title}",
                "link": link,
                "guid": f"nfra-{doc_id}",
                "date": parse_date(row.get("publishDate") or ""),
                "category": f"{label} · {category}",
                "content": content,
            }
        )
    print(f"  got {len(items)} items")
    return items


def build_rss(items: list, output_path: str) -> None:
    items.sort(key=lambda x: x["date"], reverse=True)
    items = items[:MAX_ITEMS_TOTAL]
    now = format_datetime(datetime.now(TZ_CN))
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">',
        "<channel>",
        "<title>国家金融监督管理总局（山东 / 青岛）行政许可</title>",
        f"<link>{BASE}/nfra/</link>",
        "<description>自动抓取山东监管局与青岛监管局行政许可批复，包含全文</description>",
        "<language>zh-CN</language>",
        f"<lastBuildDate>{now}</lastBuildDate>",
    ]
    for item in items:
        body_html = "<br/>".join(escape(ln) for ln in item["content"].splitlines())
        out += [
            "<item>",
            f"<title>{escape(item['title'])}</title>",
            f"<link>{escape(item['link'])}</link>",
            f'<guid isPermaLink="false">{escape(item["guid"])}</guid>',
            f"<pubDate>{format_datetime(item['date'])}</pubDate>",
            f"<category>{escape(item['category'])}</category>",
            f"<description>{escape(item['content'][:300])}</description>",
            f"<content:encoded><![CDATA[{body_html}]]></content:encoded>",
            "</item>",
        ]
    out += ["</channel>", "</rss>", ""]
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    print(f"RSS generated at {output_path} with {len(items)} items.")


def main() -> int:
    all_items = []
    for src in SOURCES:
        for item_id, category in src["categories"]:
            try:
                all_items.extend(
                    scrape_category(src["branch"], src["label"], item_id, category)
                )
            except Exception as e:
                print(f"Error scraping {src['label']}/{category}: {e}", file=sys.stderr)
    if not all_items:
        print("No items scraped; refusing to overwrite feed.", file=sys.stderr)
        return 1
    seen = {}
    for item in all_items:
        seen.setdefault(item["guid"], item)
    build_rss(list(seen.values()), "docs/rss.xml")
    return 0


if __name__ == "__main__":
    sys.exit(main())
