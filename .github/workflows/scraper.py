import os
import re
from datetime import datetime, timezone, timedelta
from bs4 import BeautifulSoup
from feedgen.feed import FeedGenerator
from playwright.sync_api import sync_playwright

URLS = [
    {
        "name": "国家金融监督管理总局-山东监管局",
        "url": "https://www.nfra.gov.cn/nfra/#/branch/shandong/ItemList/ItemListRightList/1270/1273",
    },
    {
        "name": "国家金融监督管理总局-青岛监管局",
        "url": "https://www.nfra.gov.cn/nfra/#/branch/qingdao/ItemList/ItemListRightList/1752/1755",
    },
]

MAX_ITEMS_PER_SOURCE = 15
TZ_CN = timezone(timedelta(hours=8))


def parse_date(text: str) -> datetime:
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if match:
        y, m, d = map(int, match.groups())
        return datetime(y, m, d, 0, 0, 0, tzinfo=TZ_CN)
    return datetime.now(TZ_CN)


def scrape_source(page, source_name: str, list_url: str) -> list[dict]:
    items = []
    print(f"Fetching list: {source_name} -> {list_url}")
    page.goto(list_url, wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(3000)

    # Extract list links (adjust selectors if site structure changes)
    links = page.evaluate("""() => {
        const results = [];
        const anchors = document.querySelectorAll('a[href]');
        for (const a of anchors) {
            const href = a.href || '';
            const text = (a.innerText || '').trim();
            if (text.length > 5 && (href.includes('ItemDetail') || href.includes('doc') || href.includes('html'))) {
                const parentText = a.parentElement ? a.parentElement.innerText : '';
                results.push({ title: text, url: href, context: parentText });
            }
        }
        return results;
    }""")

    seen = set()
    for entry in links:
        if entry["url"] in seen:
            continue
        seen.add(entry["url"])
        items.append({
            "source": source_name,
            "title": f"[{source_name.split('-')[-1]}] {entry['title']}",
            "url": entry["url"],
            "date": parse_date(entry["context"]),
            "content": "",
        })
        if len(items) >= MAX_ITEMS_PER_SOURCE:
            break

    # Fetch full text for each article
    for item in items:
        try:
            print(f"Fetching article: {item['url']}")
            page.goto(item["url"], wait_until="networkidle", timeout=45000)
            page.wait_for_timeout(2000)
            html = page.content()
            soup = BeautifulSoup(html, "html.parser")
            for tag in soup(["script", "style", "nav", "header", "footer"]):
                tag.decompose()
            body = (
                soup.select_one(".detail-content, .article-content, .content, #content, main")
                or soup.body
            )
            item["content"] = body.get_text("\n", strip=True) if body else ""
        except Exception as e:
            print(f"Failed to fetch {item['url']}: {e}")
            item["content"] = f"全文抓取失败，请点击原文链接查看：{item['url']}"

    return items


def build_rss(all_items: list[dict], output_path: str):
    fg = FeedGenerator()
    fg.title("国家金融监督管理总局（山东 / 青岛）合并订阅")
    fg.link(href="https://www.nfra.gov.cn/nfra/", rel="alternate")
    fg.description("自动抓取山东监管局与青岛监管局更新并包含全文")
    fg.language("zh-CN")

    all_items.sort(key=lambda x: x["date"], reverse=True)

    for item in all_items:
        fe = fg.add_entry()
        fe.id(item["url"])
        fe.title(item["title"])
        fe.link(href=item["url"])
        fe.pubDate(item["date"])
        fe.content(item["content"], type="text")

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    fg.rss_file(output_path, pretty=True)
    print(f"RSS generated at {output_path} with {len(all_items)} items.")


def main():
    all_items = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        page = context.new_page()
        for src in URLS:
            try:
                all_items.extend(scrape_source(page, src["name"], src["url"]))
            except Exception as e:
                print(f"Error scraping {src['name']}: {e}")
        browser.close()

    build_rss(all_items, "docs/rss.xml")


if __name__ == "__main__":
    main()
