#!/usr/bin/env python3
"""
Fix pagination links in paginated listings (home page, tags, categories, authors).

The mirror rewrote pagination links relative to the wrong directory, so on
`page/M/index.html` a link to page N pointed at `../../N/index.html` (or
`../../../../N/index.html` in nested listings) instead of `../N/index.html`.
An earlier pass also redirected some of those links to unrelated tag pages
(`../../tag/3/index.html`), and listing index pages linked to the home page's
`page/N/` instead of their own.

Only links inside pagination markup are touched: the `stuumblr-pagination`
block, `page-numbers` anchors and `<link rel="prev|next">`. A link is only
rewritten when its new target exists.

Usage: scripts/14-fix-pagination-links.py [--dry-run]
"""
import re
import sys
from collections import Counter
from pathlib import Path

ARCHIVE = Path(__file__).resolve().parent.parent / 'archive'

PAGINATION_DIV = re.compile(rb'(<div class="stuumblr-pagination">)(.*?)(</div>)', re.S)
TAG = re.compile(rb'<(?:a|link)\b[^>]*>')
A_PAGE_NUMBERS = re.compile(rb'(<a\b[^>]*class="[^"]*\bpage-numbers\b[^"]*"[^>]*>)([^<]*)(</a>)')
LINK_PREV_NEXT = re.compile(rb'<link\b[^>]*\brel="(?:prev|next)"[^>]*>')
HREF = re.compile(rb'href="([^"]*)"')

# Hrefs seen in pagination markup on page/M/index.html.
PAGE_TO_N = re.compile(rb'^(?:\.\./)+(?:tag/)?(\d+)/index\.html$')
PAGE_TO_FIRST = re.compile(rb'^(?:\.\./)+index\.html$')
# Hrefs seen in pagination markup on a listing's own index.html.
INDEX_TO_N = re.compile(rb'^(?:\.\./)*page/(\d+)/index\.html$')

stats = Counter()
problems = []


def new_href(href, section, on_page):
    """Return the corrected href, or None to leave it alone."""
    if on_page:
        m = PAGE_TO_N.match(href)
        n = int(m.group(1)) if m else (1 if PAGE_TO_FIRST.match(href) else None)
        if n is None:
            return None
        if n == 1:
            target, fixed = section / 'index.html', b'../../index.html'
        else:
            target, fixed = section / 'page' / str(n) / 'index.html', b'../%d/index.html' % n
    else:
        m = INDEX_TO_N.match(href)
        if not m:
            return None
        n = int(m.group(1))
        target, fixed = section / 'page' / str(n) / 'index.html', b'page/%d/index.html' % n
    if not target.is_file():
        problems.append(f'missing target {target.relative_to(ARCHIVE)} for {href.decode()}')
        return None
    return fixed


def fix_tag(tag, section, on_page, text=None, where=''):
    m = HREF.search(tag)
    if not m:
        return tag
    href = m.group(1)
    fixed = new_href(href, section, on_page)
    if fixed is None:
        stats['unrecognized'] += 1
        problems.append(f'{where}: left {href.decode()}')
        return tag
    if text is not None and text.strip().isdigit():
        n = int(text.strip())
        expect = b'../../index.html' if (on_page and n == 1) else None
        if expect is None:
            expect = (b'../%d/index.html' if on_page else b'page/%d/index.html') % n
        if fixed != expect:
            stats['text-mismatch'] += 1
            problems.append(f'{where}: link text {n} but href {href.decode()}; left alone')
            return tag
    if fixed == href:
        stats['already-correct'] += 1
        return tag
    stats['fixed'] += 1
    return tag[:m.start(1)] + fixed + tag[m.end(1):]


def fix_file(path, on_page):
    section = path.parent.parent.parent if on_page else path.parent
    where = str(path.relative_to(ARCHIVE))
    data = path.read_bytes()

    def in_div(m):
        def a(t):
            tag = t.group(0)
            # Only anchors and their text: look ahead for the anchor text.
            end = inner.find(b'</a>', t.end())
            text = inner[t.end():end] if tag.startswith(b'<a') and end != -1 else None
            return fix_tag(tag, section, on_page, text, where)
        inner = m.group(2)
        return m.group(1) + TAG.sub(a, inner) + m.group(3)

    out = PAGINATION_DIV.sub(in_div, data)
    out = A_PAGE_NUMBERS.sub(
        lambda m: fix_tag(m.group(1), section, on_page, m.group(2), where) + m.group(2) + m.group(3), out)
    out = LINK_PREV_NEXT.sub(lambda m: fix_tag(m.group(0), section, on_page, None, where), out)
    return out, out != data


def listing_sections():
    """The blog's paginated listings: the home page and author/category/tag archives."""
    yield ARCHIVE
    for kind in ('author', 'category', 'tag'):
        for section in sorted((ARCHIVE / kind).iterdir()):
            if (section / 'page').is_dir():
                yield section


def main():
    dry = '--dry-run' in sys.argv
    files = []
    for section in listing_sections():
        if (section / 'index.html').is_file():
            files.append((section / 'index.html', False))
        for page in sorted((section / 'page').iterdir(), key=lambda p: p.name):
            if page.name.isdigit() and (page / 'index.html').is_file():
                files.append((page / 'index.html', True))
    changed = 0
    for path, on_page in files:
        out, diff = fix_file(path, on_page)
        if diff:
            changed += 1
            if not dry:
                path.write_bytes(out)
    print(f'{len(files)} listing files scanned, {changed} {"would change" if dry else "changed"}')
    for k, v in sorted(stats.items()):
        print(f'  {k}: {v}')
    for p in problems:
        print('  ' + p)


if __name__ == '__main__':
    main()
