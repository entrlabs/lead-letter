"""Mirror The Enterprise Weekly RSS collection and full issue articles, atomically."""
import argparse
import hashlib
import json
import re
from datetime import date
from html import escape
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from bs4 import BeautifulSoup, Comment, NavigableString

BASE = "https://entr.cc/enterprise/weekly/"
ISSUE_URL = re.compile(re.escape(BASE) + r"([a-z0-9]+(?:-[a-z0-9]+)*)/")
OUTPUT = Path(__file__).resolve().parents[1] / "public/enterprise-briefs/issues.json"
PROSE_TAGS = set("p strong em b i br ol ul li a h2 h3 h4 blockquote sup sub span table thead tbody th tr td code".split())


def fetch(url):
    request = Request(url, headers={"User-Agent": "EntrLabs-Letters/1.0"})
    with urlopen(request, timeout=25) as response:
        return response.read()


def required(root, selector):
    node = root.select_one(selector)
    if node is None or not node.get_text(strip=True):
        raise ValueError(f"Missing published article content: {selector}")
    return node


def prose(node, url, local_links):
    """Rebuild editorial markup with plain text and verified HTTP(S) links."""
    if isinstance(node, Comment):
        return ""
    if isinstance(node, NavigableString):
        return escape(str(node))
    tag = node.name
    if tag in {"svg", "script", "style", "iframe", "template"}:
        return ""
    content = "".join(prose(child, url, local_links) for child in node.children)
    if tag not in PROSE_TAGS:
        return content
    if tag == "br":
        return "<br>"
    attr = ""
    if tag == "a":
        href = urljoin(url, node.get("href", ""))
        if urlsplit(href).scheme not in {"https", "http"}:
            return content
        attr = ' href="' + escape(local_links.get(href, href), quote=True) + '"'
    return f"<{tag}{attr}>{content}</{tag}>"


def chart_markup(svg):
    # Geometry and values come from the published chart. Rebuild a static SVG
    # without executable markup, external assets or build-specific gradient IDs.
    title = required(svg, "title").get_text(strip=True)
    parts = [f'<svg viewBox="0 0 640 300" role="img" aria-labelledby="chart-title"><title id="chart-title">{escape(title)}</title>']
    attributes = {"line": ("x1", "x2", "y1", "y2"), "rect": ("x", "y", "width", "height"),
                  "circle": ("cx", "cy", "r"), "text": ("x", "y"), "polyline": ("points",)}
    if svg.get("viewbox") != "0 0 640 300":
        raise ValueError("Unrecognized chart dimensions")
    for node in svg.find_all(list(attributes)):
        tag = node.name
        attrs = []
        for name in attributes[tag]:
            value = node[name]
            if not re.fullmatch(r"[0-9eE.,+\s-]+", value):
                raise ValueError(f"Invalid chart coordinate: {value}")
            attrs.append(f'{name}="{value}"')
        classes = set(node.get("class", [])) & {"ax", "gr", "hi", "ln", "v", "l"}
        if tag == "rect" and node.get("fill", "").endswith("g)"):
            classes.add("hi")
        attrs.append('class="' + " ".join(sorted(classes)) + '"')
        parts.append(f"<{tag} {' '.join(attrs)}>{escape(node.get_text())}</{tag}>")
    if not svg.select("rect, polyline"):
        raise ValueError("Missing chart series")
    return "".join(parts) + "</svg>"


def read_issue(url, slug, local_links):
    soup = BeautifulSoup(fetch(url), "html.parser")
    article = required(soup, "article.ib-main")
    meta = required(soup, ".ih-meta")
    def plain(root, selector):
        return required(root, selector).get_text(" ", strip=True)
    def fragment(root, selector):
        return prose(required(root, selector), url, local_links).strip()
    def section(selector):
        node = required(article, selector)
        required(node, ".part-k").decompose()
        return prose(node, url, local_links).strip()

    published = required(meta, "time")["datetime"][:10]
    date.fromisoformat(published)
    figure = required(article, "figure.chart")
    required(article, ".srcs ol li a[href]")
    required(article, "section[aria-labelledby=pt3] p")
    required(article, ".act p")
    return {
        "slug": slug, "url": url, "issue": plain(meta, ".chip-d"),
        "sample": meta.select_one(".chip-d.s") is not None, "date": published,
        "title": plain(soup, ".ih h1"), "description": plain(soup, ".ih .lead"),
        "number": plain(article, ".nc-num"), "label": plain(article, ".nc-lbl"),
        "numberSource": fragment(article, ".nc-src"), "chartTitle": plain(figure, "figcaption"),
        "chart": chart_markup(required(figure, "svg")), "chartNote": fragment(figure, ".chart-n"),
        "body": section("section[aria-labelledby=pt3]"), "action": fragment(article, ".act"),
        "sources": section(".srcs"), "signature": fragment(article, "section[aria-label=Author]"),
    }


def sync(only_new):
    feed = fetch(BASE + "rss.xml")
    feed_hash = hashlib.sha256(feed).hexdigest()
    if only_new and OUTPUT.exists() and json.loads(OUTPUT.read_text())["feedHash"] == feed_hash:
        return
    links = {}
    for item in ElementTree.fromstring(feed).findall("./channel/item"):
        url = item.findtext("link", "")
        match = ISSUE_URL.fullmatch(url)
        if not match or url in links:
            raise ValueError(f"Unexpected RSS issue URL: {url}")
        links[url] = match[1]
    if not links:
        raise ValueError("Empty Enterprise RSS collection")
    local_links = {url: f"/enterprise-briefs/{slug}/" for url, slug in links.items()}
    issues = [read_issue(url, slug, local_links) for url, slug in links.items()]
    issues.sort(key=lambda issue: (issue["date"], issue["slug"]), reverse=True)
    snapshot = {"feedHash": feed_hash, "issues": issues}
    pending = OUTPUT.with_suffix(".tmp")
    pending.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pending.replace(OUTPUT)
    print(f"Verified {len(issues)} published issues")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--only-new", action="store_true")
    sync(parser.parse_args().only_new)
