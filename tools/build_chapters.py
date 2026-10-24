"""Mirror the Word chapters in poems/ onto the website and into the eBook.

Usage (from the site folder): python -I tools/build_chapters.py .
Only document body text is read; Word headers/footers (page numbers) are ignored.
"""
import html, re, sys, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

root = Path(sys.argv[1])
code, poems = root / "Code", root / "poems"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

def slug(title):
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") + ".html"


def flag(rpr, tag):
    el = rpr.find(W + tag) if rpr is not None else None
    return el is not None and el.get(W + "val", "true") not in ("0", "false", "none")


def twips_after(ppr, default):
    sp = ppr.find(W + "spacing") if ppr is not None else None
    if sp is not None and sp.get(W + "after") is not None:
        return int(sp.get(W + "after"))
    return default


def read_doc(path):
    z = zipfile.ZipFile(path)
    styles = z.read("word/styles.xml").decode("utf8")
    m = re.search(r'<w:docDefaults>.*?<w:spacing[^>]*w:after="(\d+)"', styles, re.S)
    default_after = int(m.group(1)) if m else 0
    body = ET.fromstring(z.read("word/document.xml")).find(W + "body")
    paras = []
    for p in body.findall(W + "p"):
        ppr = p.find(W + "pPr")
        jc = ppr.find(W + "jc") if ppr is not None else None
        ind = ppr.find(W + "ind") if ppr is not None else None
        lines, cur, size = [], [], None
        for r in p.iter(W + "r"):
            rpr = r.find(W + "rPr")
            sz = rpr.find(W + "sz") if rpr is not None else None
            if sz is not None:
                size = int(sz.get(W + "val")) / 2
            for ch in r:
                if ch.tag == W + "t" and ch.text:
                    t = html.escape(ch.text, quote=False)
                    if flag(rpr, "i"):
                        t = f"<em>{t}</em>"
                    if flag(rpr, "b"):
                        t = f"<strong>{t}</strong>"
                    cur.append(t)
                elif ch.tag == W + "br" and ch.get(W + "type") != "page":
                    lines.append("".join(cur)); cur = []
        lines.append("".join(cur))
        indent = 0
        if ind is not None:
            indent = int(ind.get(W + "left", 0) or 0) + int(ind.get(W + "firstLine", 0) or 0)
        paras.append(dict(
            lines=[re.sub(r"</em><em>|</strong><strong>", "", l) for l in lines],
            center=jc is not None and jc.get(W + "val") == "center",
            tight=twips_after(ppr, default_after) <= 100,
            size=size, indent=indent,
        ))
    return paras


def block_html(p):
    text = "".join(p["lines"]).strip()
    if not text:
        return '<div class="doc-blank"></div>'
    cls = ["doc-p"]
    if p["tight"]:
        cls.append("tight")
    if p["size"] and p["size"] <= 10:
        cls.append("doc-small")
    style = ""
    if p["indent"]:
        # Word body width on A4 with 1in margins is 9026 twips; keep the same proportion
        style = f' style="margin-left: {round(p["indent"] / 9026 * 100)}%"'
    if len(p["lines"]) > 1:
        inner = "".join(f'<span class="doc-l">{l}</span>' for l in p["lines"])
    else:
        inner = p["lines"][0]
    return f'<div class="{" ".join(cls)}"{style}>{inner}</div>'


def chapter(src):
    """Chapter number and title come from the document's own centred heading."""
    paras = read_doc(src)
    assert paras[0]["center"], src
    heading = re.sub(r"<[^>]+>", "", "".join(paras[0]["lines"])).strip()
    m = re.fullmatch(r"Chapter (\d+):\s*(.+)", html.unescape(heading))
    assert m, f"{src.name}: heading {heading!r} is not 'Chapter N: Title'"
    rest = paras[1:]
    while rest and not "".join(rest[-1]["lines"]).strip():
        rest.pop()  # trailing empty paragraphs
    return int(m.group(1)), m.group(2), heading, [block_html(p) for p in rest]


CHAPTERS = sorted(chapter(f) for f in poems.glob("Chapter *.docx"))
numbers = [c[0] for c in CHAPTERS]
assert len(set(numbers)) == len(numbers), f"duplicate chapter numbers: {numbers}"

MENU = [
    (slug(t), f'<span class="menu-chapter">Chapter {n}</span>{html.escape(t)}') for n, t, _, _ in CHAPTERS
] + [("about.html", "About Me"), ("contact.html", "Contact Me"), ("ebook-demo.html", "eBook")]


def menu_html(current):
    items = "\n".join(
        f'      <li><a href="{h}"{" class=\"active\"" if h == current else ""}>{label}</a></li>' for h, label in MENU)
    return f'<ul class="menu-nav">\n{items}\n    </ul>'


template = (code / "isaiah.html").read_text(encoding="utf-8")

# Website chapter pages, each rebuilt from the shared poem-page template
for n, title, heading, blocks in CHAPTERS:
    page = slug(title)
    path = code / page
    t = html.escape(title, quote=False)
    s = re.sub(r"(<title>|og:title\" content=\")[^<\"]*? — A Writer's Block", lambda m: f"{m.group(1)}{t} — A Writer's Block", template)
    s = re.sub(r"title: '[^']*? — A Writer\\'s Block'", lambda m: "title: '" + t.replace("'", "\\'") + " — A Writer\\'s Block'", s)
    body = "\n".join("      " + b.replace("\n", "\n      ") for b in blocks)
    s = re.sub(r'<div class="poem-header">.*?</div>',
               f'<div class="poem-header">\n      <h2 class="chapter-heading">{heading}</h2>\n    </div>', s, count=1, flags=re.S)
    s = re.sub(r'(<div class="poem-body doc">|<div class="poem-body">)\n.*?(\n    </div>\n\n    <!-- SHARE -->)',
               lambda m: '<div class="poem-body doc">\n' + body + m.group(2), s, count=1, flags=re.S)
    assert "chapter-heading" in s and "poem-body doc" in s, page
    path.write_text(s, encoding="utf-8")
    print("page", page)

for f in sorted(code.glob("*.html")):
    s = f.read_text(encoding="utf-8")
    new = re.sub(r'<ul class="menu-nav">.*?</ul>', lambda m: menu_html(f.name), s, count=1, flags=re.S)
    if new != s:
        f.write_text(new, encoding="utf-8")

# eBook chapter sections, between markers in ebook-demo.html
sections = []
for n, title, heading, blocks in CHAPTERS:
    inner = "\n".join("            " + b.replace("\n", "\n            ") for b in blocks)
    sections.append(
        f'          <section class="book-section doc" data-title="{heading}">\n'
        f'            <h2 class="chapter-heading">{heading}</h2>\n{inner}\n          </section>')
book = code / "ebook-demo.html"
s = book.read_text(encoding="utf-8")
s, k = re.subn(r"(<!-- CHAPTERS:START -->\n).*?( *<!-- CHAPTERS:END -->)",
               lambda m: m.group(1) + "\n".join(sections) + "\n" + m.group(2), s, flags=re.S)
assert k == 1, "chapter markers missing in ebook-demo.html"
book.write_text(s, encoding="utf-8")
print("ebook chapters", len(sections))

# ---- Downloadable PDF: the same book printed to A5 by headless Chrome/Edge ----
import os, shutil, subprocess, tempfile

front = re.findall(r'<section class="book-section" data-nonum>\n(.*?)\n *</section>', s, re.S)
assert len(front) == 3, "expected title page, foreword and contents in ebook-demo.html"
contents = "".join(f"<p>{h}</p>" for _, _, h, _ in CHAPTERS)
front[2] = front[2].replace('<div class="contents-list"></div>', f'<div class="contents-list">{contents}</div>')
print_html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><title>A Writer's Block</title>
<link href="https://fonts.googleapis.com/css2?family=Lora:ital,wght@0,400;0,600;0,700;1,400&display=swap" rel="stylesheet">
<style>
  @page {{ size: A5; margin: 20mm 16mm 18mm 20mm;
          @bottom-center {{ content: counter(page); font: 8pt Lora, Georgia, serif; color: #999; }} }}
  @page front {{ @bottom-center {{ content: none; }} }}
  body {{ margin: 0; font-family: Lora, Georgia, serif; font-size: 10.5pt; line-height: 1.45; color: #2c2c2c; }}
  section {{ break-before: page; orphans: 2; widows: 2; }}
  section:first-child {{ break-before: auto; }}
  .front {{ page: front; }}
  h2 {{ font-size: 13pt; text-align: center; margin: 0 0 1.5em; }}
  .title-page {{ text-align: center; padding-top: 45mm; }}
  .title-page h1 {{ font-size: 22pt; margin: 0 0 0.3em; }}
  .title-page .subtitle {{ font-style: italic; color: #6b6b6b; margin-bottom: 2.5em; }}
  .title-page .author {{ font-size: 12pt; margin-bottom: 4em; }}
  .title-page .year {{ color: #6b6b6b; font-size: 9.5pt; }}
  .foreword-text p {{ margin: 0 0 1em; }}
  .sign-off {{ font-style: italic; color: #4a5a3a; }}
  .contents-list p {{ margin: 0.7em 0 0.7em 1em; }}
  /* Word formatting, as on the website */
  .chapter-heading {{ font-size: 1.35em; font-weight: 700; margin: 0 0 0.4em; }}
  .doc-p {{ margin: 0 0 0.67em; }}
  .doc-p.tight {{ margin-bottom: 0.42em; }}
  .doc-l {{ display: block; }}
  .doc-l, .doc-p.tight {{ padding-left: 1.25em; text-indent: -1.25em; }}
  .doc-blank {{ height: 1.45em; }}
  .doc-small {{ font-size: 0.83em; }}
  /* Keep a chapter's closing date with its last lines rather than alone on a page */
  .doc-end {{ break-inside: avoid; break-before: avoid; }}
</style></head><body>
"""


def print_blocks(blocks):
    """Group the trailing blank lines and closing date so they print together."""
    end = len(blocks) - 1
    while end > 0 and "doc-blank" in blocks[end - 1]:
        end -= 1
    return "\n".join(blocks[:end]) + '\n<div class="doc-end">' + "\n".join(blocks[end:]) + "</div>"


print_html += "\n".join(f'<section class="front">{f}</section>' for f in front) + "\n" + "\n".join(
    f'<section class="doc"><h2 class="chapter-heading">{heading}</h2>\n' + print_blocks(blocks) + "</section>"
    for _, _, heading, blocks in CHAPTERS) + "\n</body></html>\n"

browsers = [shutil.which("chrome"), shutil.which("msedge"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]
browser = next((b for b in browsers if b and os.path.exists(b)), None)
if not browser:
    print("PDF skipped: no Chrome or Edge found")
else:
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "book.html"
        src.write_text(print_html, encoding="utf-8")
        out = (code / "awritersblock_book.pdf").resolve()
        subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                        f"--user-data-dir={Path(tmp) / 'profile'}", "--virtual-time-budget=15000",
                        f"--print-to-pdf={out}", src.as_uri()],
                       check=True, timeout=120, capture_output=True)
    print("pdf", out.name, out.stat().st_size, "bytes")
