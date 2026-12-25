#!/usr/bin/env python3
"""Generate a macro-policy RSS feed from Chinese government websites.

Sources (all public, static HTML / JSON, standard library only):
- 国家发展改革委 政策栏目 5 个分栏目 (ndrc.gov.cn/xxgk/zcfb/*)
- 财政部 政策发布 (m.mof.gov.cn/zcfb, GBK-encoded pages)
- 交通运输部 规章 / 行政规范性文件 / 其他政策性文件 (xxgk.mot.gov.cn)
- 中国政府网 最新政策 (gov.cn/zhengce/zuixin/ZUIXINZHENGCE.json)
- 工业和信息化部 政策文件库·文件发布 (miit.gov.cn search-front-server API, cateid=196)
"""

import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from html.parser import HTMLParser
from xml.sax.saxutils import escape

TZ_CN = timezone(timedelta(hours=8))
MAX_PER_COLUMN = 10
MAX_TOTAL = 80
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
}

# (label, list URL, encoding)
HTML_SOURCES = [
    ("发改委·发展改革委令", "https://www.ndrc.gov.cn/xxgk/zcfb/fzggwl/", "utf-8"),
    ("发改委·规范性文件", "https://www.ndrc.gov.cn/xxgk/zcfb/ghxwj/", "utf-8"),
    ("发改委·规划文本", "https://www.ndrc.gov.cn/xxgk/zcfb/ghwb/", "utf-8"),
    ("发改委·通知", "https://www.ndrc.gov.cn/xxgk/zcfb/tz/", "utf-8"),
    ("发改委·公告", "https://www.ndrc.gov.cn/xxgk/zcfb/gg/", "utf-8"),
    ("财政部·政策发布", "http://m.mof.gov.cn/zcfb/", "gb18030"),
    ("交通运输部·规章", "https://xxgk.mot.gov.cn/gz/", "utf-8"),
    ("交通运输部·行政规范性文件", "https://xxgk.mot.gov.cn/xzgfxwj/", "utf-8"),
    ("交通运输部·其他政策性文件",
     "https://xxgk.mot.gov.cn/zhengceapp/qtwjlist_7236.html", "utf-8"),
]
GOV_JSON_URL = "https://www.gov.cn/zhengce/zuixin/ZUIXINZHENGCE.json"
GOV_MAX = 15

ARTICLE_RE = re.compile(
    r'href="([^"]*?/t(\d{8})_\d+\.html?)"[^>]*(?:title="([^"]*)")?[^>]*>(.*?)</a>',
    re.S,
)


def fetch(url: str, encoding: str = "utf-8") -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode(encoding, errors="ignore")


class TextExtractor(HTMLParser):
    """Extract readable text, preferring known article containers."""

    SKIP = {"script", "style", "head", "xml", "nav", "header", "footer"}
    BLOCK = {"p", "div", "tr", "br", "li", "h1", "h2", "h3", "h4", "table"}
    CONTAINERS = ("trs_editor_view", "TRS_Editor", "pages_content",
                  "article_con", "main_text_xxgk")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self._skip = 0
        self._container_depth = 0
        self._found_container = False

    def handle_starttag(self, tag, attrs):
        cls = dict(attrs).get("class", "") or ""
        if tag in self.SKIP:
            self._skip += 1
            return
        if any(c in cls for c in self.CONTAINERS):
            self._found_container = True
            self._container_depth = 1
            return
        if self._container_depth and tag == "div":
            self._container_depth += 1
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1
            return
        if self._container_depth and tag == "div":
            self._container_depth -= 1
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._skip:
            return
        if self._found_container and not self._container_depth:
            return
        self.parts.append(data)

    def text(self) -> str:
        lines = []
        for ln in "".join(self.parts).splitlines():
            ln = re.sub(r"[ \t\u3000]+", " ", ln).strip()
            if ln:
                lines.append(ln)
        return "\n".join(lines)


def html_to_text(page: str) -> str:
    page = re.sub(r"<!--\[if.*?<!\[endif\]-->", "", page, flags=re.S)
    parser = TextExtractor()
    try:
        parser.feed(page)
        return parser.text()
    except Exception:
        return re.sub(r"<[^>]+>", " ", html.unescape(page)).strip()


def clean_title(raw: str) -> str:
    text = re.sub(r"<[^>]+>", "", raw or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def scrape_html_source(label: str, list_url: str, encoding: str) -> list:
    print(f"Fetching {label}: {list_url}")
    page = fetch(list_url, encoding)
    items, seen = [], set()
    for href, date_str, title_attr, inner in ARTICLE_RE.findall(page):
        url = urllib.parse.urljoin(list_url, href)
        if url in seen:
            continue
        title = clean_title(title_attr) or clean_title(inner)
        if len(title) < 6:
            continue
        seen.add(url)
        try:
            date = datetime.strptime(date_str, "%Y%m%d").replace(tzinfo=TZ_CN)
        except ValueError:
            continue
        items.append({"label": label, "title": title, "url": url,
                      "date": date, "encoding": encoding})
        if len(items) >= MAX_PER_COLUMN:
            break
    print(f"  got {len(items)} items")
    return items


def scrape_gov() -> list:
    print(f"Fetching 中国政府网·最新政策: {GOV_JSON_URL}")
    data = json.loads(fetch(GOV_JSON_URL))
    items = []
    for row in data[:GOV_MAX]:
        try:
            date = datetime.strptime(row["DOCRELPUBTIME"], "%Y-%m-%d").replace(
                tzinfo=TZ_CN)
        except (KeyError, ValueError):
            continue
        items.append({"label": "中国政府网·最新政策",
                      "title": clean_title(row.get("TITLE", "")),
                      "url": row["URL"], "date": date, "encoding": "utf-8"})
    print(f"  got {len(items)} items")
    return items


def scrape_miit() -> list:
    """工信部政策文件库 (文件发布) via its public search API."""
    params = {
        "websiteid": "110000000000000", "scope": "basic", "q": "",
        "pg": str(MAX_PER_COLUMN), "cateid": "196",
        "pos": "title_text,infocontent,titlepy",
        "_cus_eq_typename": "", "_cus_eq_publishgroupname": "",
        "_cus_eq_themename": "", "begin": "", "end": "",
        "dateField": "deploytime",
        "selectFields": "title,deploytime,url,columnname,typename",
        "group": "distinct", "level": "6",
        "sortFields": '[{"name":"deploytime","type":"desc"}]', "p": "1",
    }
    url = ("https://www.miit.gov.cn/search-front-server/api/search/info?"
           + urllib.parse.urlencode(params))
    print(f"Fetching 工信部·文件发布: {url}")
    data = json.loads(fetch(url))
    results = data["data"]["searchResult"]["dataResults"] or []
    items = []
    for row in results:
        group = row.get("groupData") or []
        if not group:
            continue
        d = group[0].get("data", {})
        title = clean_title(d.get("title", ""))
        link = urllib.parse.urljoin("https://www.miit.gov.cn", d.get("url", ""))
        try:
            date = datetime.fromtimestamp(
                int(d["deploytime"]) / 1000, tz=TZ_CN)
        except (KeyError, ValueError, TypeError):
            continue
        if title and link:
            items.append({"label": "工信部·文件发布", "title": title,
                          "url": link, "date": date, "encoding": "utf-8"})
    print(f"  got {len(items)} items")
    return items


def add_full_text(item: dict) -> None:
    try:
        text = html_to_text(fetch(item["url"], item["encoding"]))
    except Exception as e:
        print(f"  full text failed {item['url']}: {e}", file=sys.stderr)
        text = ""
    # Drop obvious navigation residue: keep from first long line onward.
    lines = [ln for ln in text.splitlines() if len(ln) > 2]
    item["content"] = "\n".join(lines)[:20000] or (
        f"全文抓取失败，请点击原文链接查看：{item['url']}")


def build_rss(items: list, output_path: str) -> None:
    items.sort(key=lambda x: x["date"], reverse=True)
    items = items[:MAX_TOTAL]
    now = format_datetime(datetime.now(TZ_CN))
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">',
        "<channel>",
        "<title>宏观政策新闻源（发改委 / 财政部 / 交通运输部 / 工信部 / 中国政府网）</title>",
        "<link>https://www.gov.cn/zhengce/zuixin/</link>",
        "<description>自动抓取发改委、财政部、交通运输部、工信部政策栏目与中国政府网最新政策，包含全文</description>",
        "<language>zh-CN</language>",
        f"<lastBuildDate>{now}</lastBuildDate>",
    ]
    for item in items:
        body_html = "<br/>".join(escape(ln) for ln in item["content"].splitlines())
        out += [
            "<item>",
            f"<title>{escape('[' + item['label'] + '] ' + item['title'])}</title>",
            f"<link>{escape(item['url'])}</link>",
            f'<guid isPermaLink="true">{escape(item["url"])}</guid>',
            f"<pubDate>{format_datetime(item['date'])}</pubDate>",
            f"<category>{escape(item['label'])}</category>",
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
    for label, url, encoding in HTML_SOURCES:
        try:
            all_items.extend(scrape_html_source(label, url, encoding))
        except Exception as e:
            print(f"Error scraping {label}: {e}", file=sys.stderr)
    try:
        all_items.extend(scrape_miit())
    except Exception as e:
        print(f"Error scraping 工信部: {e}", file=sys.stderr)
    try:
        all_items.extend(scrape_gov())
    except Exception as e:
        print(f"Error scraping 中国政府网: {e}", file=sys.stderr)
    if not all_items:
        print("No items scraped; refusing to overwrite feed.", file=sys.stderr)
        return 1
    seen, unique = set(), []
    for item in all_items:
        if item["url"] not in seen:
            seen.add(item["url"])
            unique.append(item)
    unique.sort(key=lambda x: x["date"], reverse=True)
    unique = unique[:MAX_TOTAL]
    for item in unique:
        add_full_text(item)
    build_rss(unique, "docs/macro.xml")
    return 0


if __name__ == "__main__":
    sys.exit(main())
