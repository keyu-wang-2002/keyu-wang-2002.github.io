#!/usr/bin/env python3
"""Build the bilingual blog pages under /blog/ from Obsidian notes.

    python3 _blog/build.py

Reads each post's Chinese and English notes from the Obsidian vault, converts
them to HTML (Obsidian-flavoured Markdown: ![[image]] embeds, single newlines
as line breaks, tab-indented lists), copies and downsizes the images, and writes:

    blog/index.html               list of posts
    blog/<slug>/index.html        the post, with an English | 中文 switch
    blog/<slug>/img/*             images used by the post

The generated files have no front matter, so Jekyll copies them as-is.
Edit the notes in Obsidian, rerun this script, then commit and push.
Standard library only; images are resized with macOS `sips` when available.
"""
import html
import json
import re
import shutil
import subprocess
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
VAULT = Path.home() / "Documents" / "Obsidian Vault"
SITE_URL = "https://keyu-wang-2002.github.io"
AUTHOR = "Keyu Wang"
GA_ID = "G-2NXEB1M23B"  # same tag as the homepage
MAX_IMG_WIDTH = 1600

POSTS = [
    {
        "slug": "learning-to-pretrain",
        "date": "2026-12-22",
        "default_lang": "zh",
        "sources": {
            "zh": "Learning to Pre-train.md",
            "en": "Learning to Pre-train (English).md",
        },
        "description": {
            "zh": "开放前沿预训练学习随笔：计算效率、优化稳定性、系统利用率、缩放定律与超参迁移，以及 2026 年国模杂记。",
            "en": "Notes on open frontier pre-training: compute efficiency, optimization stability, "
                  "system utilization, scaling laws and hyperparameter transfer, and a look at Chinese models in 2026.",
        },
        "translated_from": {"en": "zh"},
    },
]

LABELS = {
    "en": {
        "blog": "Blog",
        "blog_lead": "Notes and essays, mostly on pre-training.",
        "contents": "Contents",
        "min_read": "{} min read",
        "translated": "Translated from the Chinese original",
        "home": "Homepage",
        "all_posts": "All posts",
        "top": "Back to top",
        "figure": "Figure {}",
    },
    "zh": {
        "blog": "博客",
        "blog_lead": "随笔与笔记，主要关于预训练。",
        "contents": "目录",
        "min_read": "约 {} 分钟阅读",
        "translated": "译自中文原文",
        "home": "主页",
        "all_posts": "全部文章",
        "top": "回到顶部",
        "figure": "图 {}",
    },
}
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
CONTENTS_LABELS = {"目录", "contents", "table of contents"}


def fmt_date(iso, lang):
    d = date.fromisoformat(iso)
    if lang == "zh":
        return f"{d.year} 年 {d.month} 月 {d.day} 日"
    return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"


# ---------------------------------------------------------------- images

def find_in_vault(name):
    direct = VAULT / name
    if direct.exists():
        return direct
    for p in VAULT.rglob(name):
        if ".obsidian" not in p.parts:
            return p
    raise FileNotFoundError(f"image not found in vault: {name}")


def image_size(path):
    try:
        out = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(path)],
                             capture_output=True, text=True, check=True).stdout
        w = int(re.search(r"pixelWidth: (\d+)", out).group(1))
        h = int(re.search(r"pixelHeight: (\d+)", out).group(1))
        return w, h
    except (OSError, subprocess.CalledProcessError, AttributeError):
        return None


def web_name(name):
    stem, _, ext = name.rpartition(".")
    stem = re.sub(r"^pasted[ -]image[ -]*", "", stem, flags=re.I)
    stem = re.sub(r"[^A-Za-z0-9]+", "-", stem).strip("-").lower() or "image"
    return f"{stem}.{ext.lower()}"


class Images:
    def __init__(self, out_dir):
        self.out_dir = out_dir
        self.used = {}

    def get(self, name):
        if name in self.used:
            return self.used[name]
        src = find_in_vault(name)
        base = self.out_dir / web_name(name)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        existing = [p for p in (base, base.with_suffix(".jpg")) if p.exists()]
        if existing and existing[0].stat().st_mtime >= src.stat().st_mtime:
            dst = existing[0]
        else:
            for p in existing:
                p.unlink()
            dst = self.optimise(src, base)
        info = (f"img/{dst.name}", image_size(dst))
        self.used[name] = info
        return info

    @staticmethod
    def optimise(src, base):
        """Smallest of: original, downsized PNG, downsized JPEG (opaque images only)."""
        tmp = base.parent / ".tmp"
        tmp.mkdir(exist_ok=True)
        cands = [src]
        try:
            size = image_size(src)
            width = [] if not size or size[0] <= MAX_IMG_WIDTH else ["--resampleWidth", str(MAX_IMG_WIDTH)]
            if width:
                png = tmp / base.name
                subprocess.run(["sips", *width, str(src), "--out", str(png)], capture_output=True, check=True)
                cands.append(png)
            alpha = subprocess.run(["sips", "-g", "hasAlpha", str(src)], capture_output=True, text=True).stdout
            if src.suffix.lower() == ".png" and "hasAlpha: no" in alpha:
                jpg = tmp / base.with_suffix(".jpg").name
                subprocess.run(["sips", *width, "-s", "format", "jpeg", "-s", "formatOptions", "88",
                                str(src), "--out", str(jpg)], capture_output=True, check=True)
                cands.append(jpg)
        except (OSError, subprocess.CalledProcessError):
            pass
        best_png = min((c for c in cands if c.suffix.lower() != ".jpg"), key=lambda p: p.stat().st_size)
        best = best_png
        jpgs = [c for c in cands if c.suffix.lower() == ".jpg"]
        if jpgs and jpgs[0].stat().st_size < 0.6 * best_png.stat().st_size:
            best = jpgs[0]
        dst = base.with_suffix(".jpg") if best.suffix.lower() == ".jpg" else base
        shutil.copy2(best, dst)
        shutil.rmtree(tmp, ignore_errors=True)
        return dst

    def prune(self):
        keep = {Path(v[0]).name for v in self.used.values()}
        if self.out_dir.exists():
            for p in self.out_dir.iterdir():
                if p.name not in keep:
                    p.unlink()


# ---------------------------------------------------------------- markdown

EMBED_RE = re.compile(r"!\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")
EMBED_LINE_RE = re.compile(r"^\s*!\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]\s*$")
LIST_RE = re.compile(r"^( *)([-*+]|\d+[.)])\s+(.*)$")
HEAD_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*$")
HR_RE = re.compile(r"^([-*_])(?:\s*\1){2,}$")


def indent_of(line):
    return len(line) - len(line.lstrip(" "))


def preprocess(text):
    """Expand tabs and put every image embed on a line of its own."""
    out = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.expandtabs(4).rstrip()
        if EMBED_RE.search(line) and not EMBED_LINE_RE.match(line):
            ind = indent_of(line)
            child = ind + 2 if LIST_RE.match(line) else ind
            rest = EMBED_RE.sub("", line).rstrip()
            if rest.strip():
                out.append(rest)
            for m in EMBED_RE.finditer(line):
                out.append(" " * child + m.group(0))
        else:
            out.append(line)
    return out


def is_block_start(line):
    s = line.strip()
    return bool(HEAD_RE.match(s) or HR_RE.match(s) or s.startswith(">")
                or EMBED_LINE_RE.match(line) or LIST_RE.match(line))


def parse(lines):
    blocks, i, n = [], 0, len(lines)
    while i < n:
        line = lines[i]
        s = line.strip()
        if not s:
            i += 1
            continue
        m = HEAD_RE.match(s)
        if m:
            blocks.append(("heading", len(m.group(1)), m.group(2)))
            i += 1
            continue
        if HR_RE.match(s):
            blocks.append(("hr",))
            i += 1
            continue
        if s.startswith(">"):
            quoted = []
            while i < n and lines[i].strip().startswith(">"):
                quoted.append(re.sub(r"^>\s?", "", lines[i].strip()))
                i += 1
            blocks.append(("quote", parse(quoted)))
            continue
        m = EMBED_LINE_RE.match(line)
        if m:
            blocks.append(("image", m.group(1).strip()))
            i += 1
            continue
        if LIST_RE.match(line):
            block, i = parse_list(lines, i)
            blocks.append(block)
            continue
        para = [s]
        i += 1
        while i < n and lines[i].strip() and not is_block_start(lines[i]):
            para.append(lines[i].strip())
            i += 1
        blocks.append(("para", para))
    return blocks


def parse_list(lines, i):
    n = len(lines)
    first = LIST_RE.match(lines[i])
    base = len(first.group(1))
    ordered = first.group(2)[0].isdigit()
    start = int(re.match(r"\d+", first.group(2)).group(0)) if ordered else None
    items = []
    while i < n:
        m = LIST_RE.match(lines[i])
        if not m or len(m.group(1)) != base or m.group(2)[0].isdigit() != ordered:
            break
        head = m.group(3)
        i += 1
        body = []
        while i < n:
            if not lines[i].strip():
                j = i
                while j < n and not lines[j].strip():
                    j += 1
                if j < n and indent_of(lines[j]) > base:
                    body.extend(lines[i:j])
                    i = j
                    continue
                break
            if indent_of(lines[i]) > base:
                body.append(lines[i])
                i += 1
                continue
            break
        nonblank = [l for l in body if l.strip()]
        cut = min((indent_of(l) for l in nonblank), default=0)
        items.append((head, parse([l[cut:] for l in body])))
        j = i
        while j < n and not lines[j].strip():
            j += 1
        nxt = LIST_RE.match(lines[j]) if j < n else None
        if nxt and len(nxt.group(1)) == base and nxt.group(2)[0].isdigit() == ordered:
            i = j
            continue
        break
    return ("list", ordered, start, items), i


def inline(s):
    codes = []

    def keep_code(m):
        codes.append(m.group(1))
        return f"\x00{len(codes) - 1}\x00"

    s = re.sub(r"`([^`]+)`", keep_code, s)
    s = html.escape(s, quote=False)

    def link(m):
        text, url = m.group(1), m.group(2)
        ext = re.match(r"https?://", url) is not None
        attrs = ' target="_blank" rel="noopener"' if ext else ""
        return f'<a href="{url}"{attrs}>{text}</a>'

    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![*\w])\*(?=\S)(.+?)(?<=\S)\*(?![*\w])", r"<em>\1</em>", s)
    s = re.sub(r"\x00(\d+)\x00", lambda m: f"<code>{html.escape(codes[int(m.group(1))])}</code>", s)
    return s


def plain(s):
    return re.sub(r"<[^>]+>", "", inline(s))


class Renderer:
    def __init__(self, lang, images, label):
        self.lang = lang
        self.images = images
        self.label = label
        self.toc = []           # (level, id, text)
        self.title = None
        self.fig_no = 0
        self.top = None         # heading level of the title
        self.sec = 0
        self.sub = 0

    def render(self, blocks):
        levels = [b[1] for b in blocks if b[0] == "heading"]
        self.top = min(levels) if levels else 1
        h2_ids = []
        # pass 1: assign heading ids so the note's own contents list can link to them
        sec = 0
        for b in blocks:
            if b[0] == "heading" and b[1] == self.top + 1:
                sec += 1
                h2_ids.append(f"{self.lang}-s{sec}")
        self.h2_ids = h2_ids
        return self.blocks(blocks, top_level=True)

    def blocks(self, blocks, top_level=False):
        out = []
        k = 0
        while k < len(blocks):
            b = blocks[k]
            kind = b[0]
            if kind == "heading":
                out.append(self.heading(b[1], b[2]))
            elif kind == "hr":
                out.append("<hr>")
            elif kind == "quote":
                out.append(f"<blockquote>\n{self.blocks(b[1])}\n</blockquote>")
            elif kind == "image":
                out.append(self.figure(b[1]))
            elif kind == "list":
                out.append(self.list(b))
            elif kind == "para":
                nxt = blocks[k + 1] if k + 1 < len(blocks) else None
                label = re.fullmatch(r"\*\*(.+?)\*\*[:：]?", b[1][0].strip()) if len(b[1]) == 1 else None
                if (top_level and label and label.group(1).strip().lower() in CONTENTS_LABELS
                        and nxt and nxt[0] == "list" and len(nxt[3]) == len(self.h2_ids)):
                    out.append(self.contents_box(label.group(1), nxt))
                    k += 2
                    continue
                out.append("<p>" + "<br>\n".join(inline(l) for l in b[1]) + "</p>")
            k += 1
        return "\n".join(x for x in out if x)

    def heading(self, level, text):
        if level == self.top and self.title is None:
            self.title = text
            return ""
        if level == self.top + 1:
            self.sec += 1
            self.sub = 0
            hid, tag = f"{self.lang}-s{self.sec}", "h2"
        elif level == self.top + 2:
            self.sub += 1
            hid, tag = f"{self.lang}-s{self.sec}-{self.sub}", "h3"
        else:
            return f"<h4>{inline(text)}</h4>"
        self.toc.append((tag, hid, plain(text)))
        return (f'<{tag} id="{hid}">{inline(text)}'
                f'<a class="anchor" href="#{hid}" aria-hidden="true" tabindex="-1">#</a></{tag}>')

    def figure(self, name):
        src, size = self.images.get(name)
        self.fig_no += 1
        dims = f' width="{size[0]}" height="{size[1]}"' if size else ""
        alt = html.escape(self.label["figure"].format(self.fig_no))
        return (f'<figure><a class="zoom" href="{src}">'
                f'<img src="{src}" alt="{alt}"{dims} loading="lazy" decoding="async"></a></figure>')

    def list(self, b):
        _, ordered, start, items = b
        tag = "ol" if ordered else "ul"
        attr = f' start="{start}"' if ordered and start not in (None, 1) else ""
        lis = []
        for head, children in items:
            inner = inline(head)
            if children:
                inner += "\n" + self.blocks(children)
            lis.append(f"<li>{inner}</li>")
        return f"<{tag}{attr}>\n" + "\n".join(lis) + f"\n</{tag}>"

    def contents_box(self, label, lst):
        lis = "\n".join(f'<li><a href="#{hid}">{inline(head)}</a></li>'
                        for (head, _), hid in zip(lst[3], self.h2_ids))
        return (f'<nav class="toc-inline" aria-label="{html.escape(plain(label))}">'
                f'<p class="toc-label">{inline(label)}</p>\n<ol>\n{lis}\n</ol></nav>')


def reading_minutes(text, lang):
    body = re.sub(r"!\[\[[^\]]+\]\]|\(https?://[^)]+\)", "", text)
    cjk = len(re.findall(r"[\u4e00-\u9fff]", body))
    words = len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'’-]*", body))
    minutes = cjk / 400 + words / 230
    return max(1, round(minutes))


# ---------------------------------------------------------------- pages

EARLY_LANG_JS = (
    "(function(){var r=document.documentElement,l=null;"
    "try{l=new URL(location.href).searchParams.get('lang')}catch(e){}"
    "if(l!=='en'&&l!=='zh'){try{l=localStorage.getItem('blog-lang')}catch(e){}}"
    "if(l!=='en'&&l!=='zh'){l=/^zh/i.test(navigator.language||'')?'zh':'en'}"
    "r.setAttribute('data-lang',l);r.setAttribute('lang',l==='zh'?'zh-CN':'en');})();"
)


def head(title, description, url, default_lang, titles, depth):
    up = "../" * depth
    t = html.escape(title)
    d = html.escape(description)
    return f"""<!doctype html>
<html lang="{'zh-CN' if default_lang == 'zh' else 'en'}" data-lang="{default_lang}" data-titles='{html.escape(json.dumps(titles, ensure_ascii=False), quote=True)}'>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{t}</title>
  <meta name="description" content="{d}">
  <meta name="author" content="{AUTHOR}">
  <link rel="canonical" href="{url}">
  <meta property="og:type" content="article">
  <meta property="og:title" content="{t}">
  <meta property="og:description" content="{d}">
  <meta property="og:url" content="{url}">
  <meta name="twitter:card" content="summary">
  <link rel="icon" href="{up}assets/pkq.png" type="image/png">
  <script>{EARLY_LANG_JS}</script>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;650;700&display=swap">
  <link rel="stylesheet" href="{up}assets/css/blog.css">
  <script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>
  <script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}gtag('js',new Date());gtag('config','{GA_ID}');</script>
</head>"""


def topbar(depth, langs=("en", "zh")):
    up = "../" * depth
    blog_href = "./" if depth == 1 else "../"
    crumbs = (f'<a href="{up}">{AUTHOR}</a><span class="sep">/</span>'
              f'<a class="crumb-blog" href="{blog_href}">'
              + "".join(f'<span data-l="{l}">{LABELS[l]["blog"]}</span>' for l in langs) + "</a>")
    switch = ('<div class="lang-switch" role="group" aria-label="Language">'
              '<button type="button" data-set-lang="en" aria-pressed="false">English</button>'
              '<span class="sep">|</span>'
              '<button type="button" data-set-lang="zh" aria-pressed="false">中文</button></div>')
    return (f'<header class="topbar" id="top"><div class="topbar-inner">'
            f'<nav class="crumbs" aria-label="Breadcrumb">{crumbs}</nav>{switch}</div></header>')


def build_post(post):
    slug = post["slug"]
    out_dir = REPO / "blog" / slug
    images = Images(out_dir / "img")
    url = f"{SITE_URL}/blog/{slug}/"
    articles, sides, titles = [], [], {}
    for lang in ("en", "zh"):
        text = (VAULT / post["sources"][lang]).read_text(encoding="utf-8")
        r = Renderer(lang, images, LABELS[lang])
        body = r.render(parse(preprocess(text)))
        title = r.title or slug
        titles[lang] = f"{plain(title)} · {AUTHOR}"
        lab = LABELS[lang]
        meta = [f'<time datetime="{post["date"]}">{fmt_date(post["date"], lang)}</time>',
                lab["min_read"].format(reading_minutes(text, lang))]
        if lang in post.get("translated_from", {}):
            other = post["translated_from"][lang]
            meta.append(f'<span>{lab["translated"]} · '
                        f'<a href="?lang={other}" data-switch="{other}">{"中文" if other == "zh" else "English"}</a></span>')
        meta_html = '<span class="dot">·</span>'.join(f"<span>{m}</span>" for m in meta)
        articles.append(f"""<article class="post" data-l="{lang}" lang="{'zh-CN' if lang == 'zh' else 'en'}">
<header class="post-header">
<h1>{inline(title)}</h1>
<div class="post-meta">{meta_html}</div>
</header>
<div class="prose">
{body}
</div>
<footer class="post-footer">
<span><a href="../">← {lab["all_posts"]}</a> · <a href="../../">{lab["home"]}</a></span>
<a href="#top">↑ {lab["top"]}</a>
</footer>
</article>""")
        sub = ' class="sub"'
        toc = "\n".join(f'<li><a href="#{hid}"{sub if tag == "h3" else ""}>{html.escape(t)}</a></li>'
                        for tag, hid, t in r.toc)
        sides.append(f'<aside class="toc-side" data-l="{lang}"><nav aria-label="{lab["contents"]}">'
                     f'<p class="toc-label">{lab["contents"]}</p><ul>\n{toc}\n</ul></nav></aside>')
        post.setdefault("titles", {})[lang] = plain(title)
    images.prune()

    d = post["default_lang"]
    page = "\n".join([
        head(titles[d], post["description"][d], url, d, titles, depth=2),
        "<body>",
        topbar(2),
        '<main class="layout">',
        '<div class="main-col">',
        *articles,
        "</div>",
        *sides,
        "</main>",
        '<div class="lightbox" hidden><img alt=""></div>',
        '<script src="../../assets/js/blog.js"></script>',
        "<script>document.querySelectorAll('[data-switch]').forEach(function(a){a.addEventListener('click',function(e){"
        "e.preventDefault();document.querySelector('.lang-switch button[data-set-lang=\"'+a.getAttribute('data-switch')+'\"]').click();"
        "window.scrollTo(0,0);});});</script>",
        "</body>",
        "</html>",
        "",
    ])
    (out_dir / "index.html").write_text(page, encoding="utf-8")
    print(f"wrote blog/{slug}/index.html ({len(images.used)} images)")


def build_index():
    posts = sorted(POSTS, key=lambda p: p["date"], reverse=True)
    titles = {l: f'{LABELS[l]["blog"]} · {AUTHOR}' for l in ("en", "zh")}
    parts = []
    for lang in ("en", "zh"):
        lab = LABELS[lang]
        items = "\n".join(
            f'<li class="post-item"><a class="title" href="{p["slug"]}/">{html.escape(p["titles"][lang])}</a>'
            f'<div class="date"><time datetime="{p["date"]}">{fmt_date(p["date"], lang)}</time></div>'
            f'<p>{html.escape(p["description"][lang])}</p></li>'
            for p in posts)
        parts.append(f'<section data-l="{lang}" lang="{"zh-CN" if lang == "zh" else "en"}">'
                     f'<h1>{lab["blog"]}</h1><p class="lead">{lab["blog_lead"]}</p>'
                     f'<ul class="post-list">\n{items}\n</ul></section>')
    page = "\n".join([
        head(titles["en"], LABELS["en"]["blog_lead"], f"{SITE_URL}/blog/", "en", titles, depth=1),
        "<body>",
        topbar(1),
        '<main class="blog-index">',
        *parts,
        "</main>",
        '<script src="../assets/js/blog.js"></script>',
        "</body>",
        "</html>",
        "",
    ])
    (REPO / "blog" / "index.html").write_text(page, encoding="utf-8")
    print("wrote blog/index.html")


if __name__ == "__main__":
    for p in POSTS:
        build_post(p)
    build_index()
