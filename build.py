#!/usr/bin/env python3
"""Static gavinbryars.com staging build.

Reads posts and events from the Payload API, renders every post and event page,
copies the section/listing pages from templates/, downloads the media unchanged
from /api/media/file/ and writes the site to _site/.
Run: python3 build.py   (BUILD_LOCAL=dir reads posts.json/events.json/media.json from dir)
"""
import json, os, re, html, posixpath, urllib.parse, urllib.request, shutil, sys, datetime
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '_site')
TPL = os.path.join(HERE, 'templates')
API = 'https://gavinbryars.com/api'
E = html.escape
UA = {'User-Agent': 'Mozilla/5.0 (staging build)'}
BUDGET = int(os.environ.get('MEDIA_BUDGET_MB', '900')) * 1000000
SKIP_MEDIA = os.environ.get('SKIP_MEDIA') == '1'
MEDIA_BASE = os.environ.get('MEDIA_BASE') or ('https://gavinbryars.com/api/media/file' if SKIP_MEDIA else '')


def api_all(coll):
    loc = os.environ.get('BUILD_LOCAL')
    if loc and os.path.exists('%s/%s.json' % (loc, coll)):
        return json.load(open('%s/%s.json' % (loc, coll)))
    out, page = [], 1
    while True:
        u = '%s/%s?limit=100&depth=2&page=%d&sort=createdAt' % (API, coll, page)
        d = json.load(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=120))
        out += d['docs']
        if not d.get('hasNextPage'):
            return out
        page += 1


POSTS = {p['slug']: p for p in api_all('post') if p.get('_status', 'published') == 'published'}
EVENTS = {e['slug']: e for e in api_all('event') if e.get('_status', 'published') == 'published'}
MEDIA_SIZE = {}
for m in api_all('media'):
    if m.get('filename'):
        MEDIA_SIZE[m['filename']] = m.get('filesize') or 0

PH = 'post/not-built'
REF_PAGES = {}
for f in sorted(os.listdir(TPL)):
    if f.startswith('idx_'):
        n = f[4:-6]  # strip idx_ and _.html
        REF_PAGES['' if n == '' else n.replace('_', '/')] = f
BUILT = set(REF_PAGES) | {'post/' + s for s in POSTS} | {'events/' + s for s in EVENTS} | {PH}
NEED = {}  # media filename -> size
MISSING_LINKS = {}

IMG_RE = re.compile(r'https://gavinbryars\.com/_next/image\?url=(?:%2F|/)api(?:%2F|/)media(?:%2F|/)file(?:%2F|/)([^&"\' ]+?)(?:&amp;|&)w=\d+(?:&amp;|&)q=\d+')


def depth(d):
    return 0 if d == '' else len(d.split('/'))


def rel(d, target):
    if target.startswith('http'):
        return target
    return ('../' * depth(d)) + target


def murl(p):
    """Quote a local media path for use in a URL; pass absolute URLs through."""
    return p if p.startswith('http') else urllib.parse.quote(p)


IMG_MAX = int(os.environ.get('IMG_MAX_MB', '5')) * 1000000   # larger images get a preview copy in media-preview/
AUDIO_MAX = int(os.environ.get('AUDIO_MAX_MB', '8')) * 1000000  # larger audio is left out of the staging copy (host limit 1 GB)
IMG_EXT = ('.png', '.jpg', '.jpeg', '.webp', '.gif')
PREVIEW = {}  # filename -> preview path


def media_path(name):
    """Path under the site root for a media file, or None when it is left out of staging.
    With MEDIA_BASE (SKIP_MEDIA builds) every file is served from the live server at original quality."""
    if MEDIA_BASE:
        return MEDIA_BASE + '/' + name
    low = name.lower()
    sz = MEDIA_SIZE.get(name, 0)
    if low.endswith(IMG_EXT):
        if sz > IMG_MAX:
            p = 'media-preview/' + name.rsplit('.', 1)[0] + '.jpg'
            PREVIEW[name] = p
            return p
        return 'media/' + name
    if low.endswith(('.mp3', '.m4a', '.wav')) and sz > AUDIO_MAX:
        return None
    return 'media/' + name


def use_media(name):
    name = urllib.parse.unquote(name)
    NEED.setdefault(name, MEDIA_SIZE.get(name, 0))
    return name


def localise(h, d):
    h = re.sub(r'\s+srcset="[^"]*"', '', h)
    h = re.sub(r'\s+sizes="[^"]*"', '', h)
    h = IMG_RE.sub(lambda m: rel(d, murl(media_path(use_media(m.group(1))))), h)
    h = h.replace('/assets/leeds-bells-cover-600.jpg', rel(d, media_path(use_media('BCGBCD032_cover.jpg'))))
    h = re.sub(r'<meta property="og:(image|url)"[^>]*>', '', h)
    h = re.sub(r'<link rel="canonical"[^>]*>', '', h)
    h = h.replace('https://gavin-redesign.sites.tab.bot/', rel(d, ''))
    return h


def fix_links(h, d):
    def sub(m):
        attr, val = m.group(1), m.group(2)
        if val.startswith(('#', 'http', 'mailto:', 'tel:', 'data:')):
            return m.group(0)
        path = val.split('#')[0].split('?')[0]
        if re.search(r'\.(css|js|svg|ico|png|jpg|jpeg|webp|woff2|pdf|mp3)$', path):
            return m.group(0)
        t = posixpath.normpath(posixpath.join(d, path)) if path else d
        t = '' if t == '.' else t.strip('/')
        if t in BUILT:
            return m.group(0)
        MISSING_LINKS[t] = MISSING_LINKS.get(t, 0) + 1
        return '%s="%s"' % (attr, rel(d, PH + '/') + ('#' + t if t else ''))
    return re.sub(r'\b(href)="([^"]*)"', sub, h)


def write(d, h):
    os.makedirs(os.path.join(ROOT, d), exist_ok=True)
    open(os.path.join(ROOT, d, 'index.html'), 'w').write(h)


# ---------- Lexical renderer
def fmt(text, f):
    t = E(text)
    if f & 64: t = '<sup>%s</sup>' % t
    if f & 32: t = '<sub>%s</sub>' % t
    if f & 16: t = '<code>%s</code>' % t
    if f & 4: t = '<s>%s</s>' % t
    if f & 8: t = '<u>%s</u>' % t
    if f & 2: t = '<em>%s</em>' % t
    if f & 1: t = '<strong>%s</strong>' % t
    return t


def link_url(f):
    f = f or {}
    u = f.get('url') or ''
    if f.get('linkType') == 'internal':
        doc = f.get('doc') or {}
        v = doc.get('value') if isinstance(doc, dict) else None
        if isinstance(v, dict) and v.get('slug'):
            return ('/events/' if doc.get('relationTo') == 'event' else '/post/') + v['slug'] + '/'
    return u or '#'


def inline(nodes, d):
    out = []
    for n in nodes or []:
        t = n.get('type')
        if t == 'text': out.append(fmt(n['text'], n.get('format', 0) or 0))
        elif t == 'linebreak': out.append('<br>')
        elif t in ('link', 'autolink'):
            u = link_url(n.get('fields'))
            if u.startswith('/'):
                u = rel(d, u.strip('/') + '/')
            ext = ' target="_blank" rel="noopener"' if u.startswith('http') else ''
            out.append('<a href="%s"%s>%s</a>' % (E(u, quote=True), ext, inline(n.get('children'), d)))
        elif t == 'tab': out.append('&emsp;')
        else: out.append(inline(n.get('children'), d))
    return ''.join(out)


def img_html(media, d, alt_default='', eager=False):
    fn = media.get('filename') if isinstance(media, dict) else None
    if not fn: return ''
    n = use_media(fn)
    path = media_path(n)
    if path is None:
        return ''
    alt = media.get('alt') or alt_default
    w, h = media.get('width'), media.get('height')
    dim = (' width="%s" height="%s"' % (w, h)) if w and h else ''
    return '<img src="%s" alt="%s"%s loading="%s" decoding="async">' % (rel(d, murl(path)), E(alt, quote=True), dim, 'eager' if eager else 'lazy')


def blocks(nodes, d):
    out = []
    for n in nodes or []:
        t = n.get('type')
        al = n.get('format') if isinstance(n.get('format'), str) else ''
        style = ' style="text-align:%s"' % al if al in ('center', 'right') else ''
        if t == 'paragraph':
            inner = inline(n.get('children'), d)
            if inner.strip(): out.append('<p%s>%s</p>' % (style, inner))
        elif t == 'heading':
            tag = n.get('tag', 'h2')
            out.append('<%s>%s</%s>' % (tag, inline(n.get('children'), d), tag))
        elif t == 'list':
            tag = 'ol' if n.get('listType') == 'number' or n.get('tag') == 'ol' else 'ul'
            out.append('<%s>%s</%s>' % (tag, ''.join('<li>%s</li>' % (blocks_or_inline(c, d)) for c in n.get('children', [])), tag))
        elif t == 'quote':
            out.append('<blockquote>%s</blockquote>' % (blocks(n.get('children'), d) or inline(n.get('children'), d)))
        elif t == 'horizontalrule':
            out.append('<hr>')
        elif t == 'upload':
            v = n.get('value') or {}
            fn = v.get('filename') if isinstance(v, dict) else None
            if fn and fn.lower().endswith(('.mp3', '.m4a', '.wav')):
                pth = media_path(use_media(fn))
                if pth:
                    out.append('<figure class="inline-audio"><audio controls preload="none" src="%s"></audio><figcaption class="meta">%s</figcaption></figure>' % (rel(d, murl(pth)), E(v.get('alt') or fn)))
                else:
                    out.append('<p class="meta">Audio: %s (not included in the staging copy, file is over %d MB)</p>' % (E(v.get('alt') or fn), AUDIO_MAX // 1000000))
            elif fn and fn.lower().endswith(('.mp4', '.mov', '.webm')):
                out.append('<figure class="inline-video"><video controls preload="none" src="%s"></video></figure>' % rel(d, murl(media_path(use_media(fn)))))
            elif fn:
                out.append('<figure class="inline-img">%s</figure>' % img_html(v, d))
        elif t == 'block' and (n.get('fields') or {}).get('blockType') == 'embed':
            out.append('<div class="htmlembed">%s</div>' % (n.get('fields') or {}).get('code', ''))
        elif t == 'block' and (n.get('fields') or {}).get('blockType') == 'columns':
            f = n.get('fields') or {}
            c1 = blocks(((f.get('columnOne') or {}).get('root') or {}).get('children'), d)
            c2 = blocks(((f.get('columnTwo') or {}).get('root') or {}).get('children'), d)
            out.append('<div class="cols"><div>%s</div><div>%s</div></div>' % (c1, c2))
        elif t == 'block':
            items = (n.get('fields') or {}).get('items') or []
            figs = ''.join('<figure>%s%s</figure>' % (img_html(i, d), ('<figcaption class="meta">%s</figcaption>' % E(i.get('caption'))) if isinstance(i, dict) and i.get('caption') else '') for i in items if isinstance(i, dict))
            if figs: out.append('<div class="gallery">%s</div>' % figs)
        else:
            out.append(blocks(n.get('children'), d))
    return ''.join(out)


def blocks_or_inline(c, d):
    kids = c.get('children') or []
    if any(k.get('type') in ('list',) for k in kids):
        return inline([k for k in kids if k.get('type') != 'list'], d) + blocks([k for k in kids if k.get('type') == 'list'], d)
    return inline(kids, d)


MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']


def dfmt(s):
    y, m, dd = int(s[:4]), int(s[5:7]), int(s[8:10])
    return '%d %s %d' % (dd, MONTHS[m - 1], y)


def dlong(s):
    dt = datetime.date(int(s[:4]), int(s[5:7]), int(s[8:10]))
    return '%s %d %s %d' % (DAYS[dt.weekday()], dt.day, MONTHS[dt.month - 1], dt.year)


def tfmt(s):
    hh, mm = int(s[11:13]), int(s[14:16])
    ap = 'am' if hh < 12 else 'pm'
    h12 = hh % 12 or 12
    return '%d%s%s' % (h12, (':%02d' % mm) if mm else '', ap)


def split_tpl(name):
    tpl = open(os.path.join(TPL, name)).read()
    return tpl[:tpl.index('<main')], tpl[tpl.index('</main>'):]


def set_head(head, title, desc=''):
    head = re.sub(r'<title>.*?</title>', lambda m: '<title>%s | Gavin Bryars</title>' % E(title), head)
    head = re.sub(r'<meta name="description" content="[^"]*">', lambda m: '<meta name="description" content="%s">' % E(desc[:200], quote=True), head)
    head = re.sub(r'<meta property="og:title" content="[^"]*">', lambda m: '<meta property="og:title" content="%s">' % E(title, quote=True), head)
    head = re.sub(r'<meta property="og:description" content="[^"]*">', '', head)
    return head


CAT_HREF = {'Compositions': 'works/compositions/', 'Recordings': 'works/recordings/', 'Journal Entries': 'journals/entries/', 'Misc. Writing': 'journals/misc/'}


def build_post(slug):
    p = POSTS[slug]
    d = 'post/' + slug
    head, foot = split_tpl('_post.html')
    title = p['title']
    desc = (p.get('meta') or {}).get('description') or p.get('excerpt') or ''
    head = set_head(head, title, desc)
    cats = [dict(c, _href=('works/%s/' if k == 'workCategories' else 'journals/%s/') % c.get('slug')) for k in ('workCategories', 'journalCategories') for c in (p.get(k) or []) if isinstance(c, dict)]
    c0 = cats[0]['name'] if cats else ''
    kicker = '<p class="kicker"><a href="%s">%s</a></p>' % (rel(d, cats[0]['_href']), E(c0)) if c0 else ''
    meta = []
    if p.get('publishedAt') and not p.get('hideDate'):
        meta.append('<span>%s</span>' % dfmt(p['publishedAt']))
    for c in cats:
        meta.append('<span><a href="%s">%s</a></span>' % (rel(d, c['_href']), E(c['name'])))
    meta_html = ' <span class="sep" aria-hidden="true">/</span> '.join(meta)
    album = ''
    imgs = [i for i in (p.get('prefixImages') or []) if isinstance(i, dict)]
    if not imgs and isinstance(p.get('coverAlbumImage'), dict):
        imgs = [p['coverAlbumImage']]
    if p.get('showPrefix') and (imgs or (p.get('prefixDescription') or '').strip() or p.get('prefixReleaseDate')):
        m = ''
        if p.get('prefixReleaseDate'):
            m += '<p class="meta">Released %s</p>' % dfmt(p['prefixReleaseDate'])
        if (p.get('prefixDescription') or '').strip():
            m += '<p class="meta album-desc">%s</p>' % '<br>'.join(E(l.strip()) for l in p['prefixDescription'].split('\n') if l.strip())
        links = ''.join('<a class="btn" href="%s" target="_blank" rel="noopener">%s<span class="arr" aria-hidden="true">\u2197</span></a>' % (E(l['url'], quote=True), E(l.get('label') or 'Link')) for l in (p.get('prefixPurchaseLinks') or []) if l.get('url'))
        if links: m += '<p class=album-links>%s</p>' % links
        imgpart = '<div class=album-img>%s</div>' % img_html(imgs[0], d, title + ' album cover', True) if imgs else ''
        album = '<section class="album wrap-wide">%s<div class="album-meta">%s</div></section>' % (imgpart, m)
    elif isinstance(p.get('coverImage'), dict) and p['coverImage'].get('filename'):
        album = '<figure class="post-cover wrap-wide">%s</figure>' % img_html(p['coverImage'], d, '', True)
    body = blocks(p['content']['root'].get('children'), d) if p.get('content') else ''
    main = '<main id="main"><article class="post"><header class="post-head wrap-text">\n%s\n<h1 class="post-title">%s</h1>\n<p class="post-meta">%s</p>\n\n</header>%s<div class="prose wrap-text">%s</div></article>\n' % (kicker, E(title), meta_html, album, body)
    write(d, fix_links(localise(head + main + foot, d), d))


def build_event(slug, today):
    e = EVENTS[slug]
    d = 'events/' + slug
    head, foot = split_tpl('_event.html')
    title = e['title']
    desc = (e.get('meta') or {}).get('description') or e.get('excerpt') or ''
    head = set_head(head, title, desc)
    date = e.get('date') or ''
    upcoming = bool(date) and (e.get('endDate') or date)[:10] >= today
    facts = ''
    if date:
        ds = dlong(date)
        if e.get('endDate') and e['endDate'][:10] != date[:10]:
            ds += ' \u2013 ' + dlong(e['endDate'])
        facts += '<div><dt>Date</dt><dd>%s</dd></div>' % ds
    if e.get('time'):
        facts += '<div><dt>Time</dt><dd>%s</dd></div>' % tfmt(e['time'])
    if e.get('location'):
        facts += '<div><dt>Venue</dt><dd>%s</dd></div>' % '<br>'.join(E(x.strip()) for x in e['location'].split(',') if x.strip())
    btn = ''
    if e.get('eventWebsite'):
        btn = '<p><a class="btn btn-solid" href="%s" target="_blank" rel="noopener">%s<span class="arr" aria-hidden="true">\u2193</span></a></p>' % (E(e['eventWebsite'], quote=True), 'Tickets &amp; information' if upcoming else 'Event website')
        btn = btn.replace('\u2193', '\u2197')
    cover = ''
    im = e.get('image') if isinstance(e.get('image'), dict) else (e.get('coverImage') if isinstance(e.get('coverImage'), dict) else None)
    if im and im.get('filename'):
        cover = '<figure class="post-cover wrap-wide">%s</figure>\n' % img_html(im, d, '', True)
    body = blocks(e['content']['root'].get('children'), d) if e.get('content') else ''
    main = '<main id="main"><article class="post event">\n<header class="post-head wrap-text"><p class="kicker"><a href="../../events/">%s</a></p>\n<h1 class="post-title">%s</h1></header>\n%s<div class="wrap-text ev-grid">\n<dl class="ev-facts">%s</dl>\n%s\n</div>\n<div class="prose wrap-text">%s</div>\n<p class="wrap-text back"><a href="../../events/">\u2190 All events</a></p></article>\n' % ('Coming up' if upcoming else 'Past event', E(title), cover, facts, btn, body)
    write(d, fix_links(localise(head + main + foot, d), d))


def _cats(p, k):
    return {c.get('slug') for c in (p.get(k) or []) if isinstance(c, dict)}


def _excerpt(p, n=180):
    t = ' '.join((p.get('excerpt') or '').split())
    if len(t) > n:
        t = t[:n].rsplit(' ', 1)[0].rstrip(' ,;:.') + '\u2026'
    return t


def _sorted(slug, key):
    L = [p for p in POSTS.values() if slug in _cats(p, key)]
    return sorted(L, key=lambda p: p.get('publishedAt') or '', reverse=True)


def gen_listing(d, h):
    """Rebuild the journal and recordings lists from the API so new posts appear."""
    parts = d.split('/')
    if len(parts) == 2 and parts[0] == 'journals':
        L = _sorted(parts[1], 'journalCategories')
        if not L:
            return h
        items = ''.join('<li><a href="../../post/%s/"><span class="jl-d">%s</span><span class="jl-b"><span class="jl-t">%s</span><span class="jl-ex">%s</span></span></a></li>' % (
            p['slug'], '' if p.get('hideDate') or not p.get('publishedAt') else dfmt(p['publishedAt']), E(p['title']), E(_excerpt(p))) for p in L)
        return re.sub(r'<ol class="jlist">.*?</ol>', lambda m: '<ol class="jlist">%s</ol>' % items, h, count=1, flags=re.S)
    if d == 'works/recordings':
        L = _sorted('recordings', 'workCategories')
        items = []
        for p in L:
            imgs = [i for i in (p.get('prefixImages') or []) if isinstance(i, dict)]
            if not imgs and isinstance(p.get('coverAlbumImage'), dict):
                imgs = [p['coverAlbumImage']]
            if not imgs and isinstance(p.get('coverImage'), dict):
                imgs = [p['coverImage']]
            im = img_html(imgs[0], 'works/recordings', '') if imgs else ''
            yr = (p.get('prefixReleaseDate') or p.get('publishedAt') or '')[:4]
            items.append('<li class="rec"><a href="../../post/%s/"><span class="rec-img">%s</span><span class="rec-t">%s</span><span class="meta">%s</span></a></li>' % (p['slug'], im, E(p['title']), yr))
        h = re.sub(r'<ul class="recs recs-all">.*?</ul>', lambda m: '<ul class="recs recs-all">%s</ul>' % ''.join(items), h, count=1, flags=re.S)
        return re.sub(r'<p class=page-sub>\d+ recordings</p>', '<p class=page-sub>%d recordings</p>' % len(L), h)
    return h


MON3 = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
COUNTRIES = {'united states', 'usa', 'us', 'uk', 'united kingdom', 'england', 'scotland', 'wales', 'belgium', 'germany', 'france', 'italy', 'netherlands', 'spain', 'portugal', 'austria', 'switzerland', 'ireland', 'canada', 'australia', 'japan', 'norway', 'sweden', 'denmark', 'finland', 'poland', 'czech republic', 'czechia', 'greece', 'iceland', 'estonia', 'lithuania', 'latvia', 'slovenia', 'croatia', 'serbia', 'hungary', 'romania', 'turkey', 'south korea', 'korea', 'taiwan', 'china', 'brazil', 'mexico', 'argentina', 'chile', 'new zealand'}


def tfmt_i(s):
    """Index-style time: 7pm, 7.30pm (dot, matching the template rows)."""
    hh, mm = int(s[11:13]), int(s[14:16])
    ap = 'am' if hh < 12 else 'pm'
    h12 = hh % 12 or 12
    return '%d%s%s' % (h12, ('.%02d' % mm) if mm else '', ap)


def _venue_city(loc):
    """First address part is the venue; the city is the last part that still has a real name
    after dropping street numbers, postcodes, state codes and country names."""
    if not loc:
        return '', ''
    parts = [x.strip() for x in loc.split(',') if x.strip()]
    venue = parts[0] if parts else ''
    city = ''
    for part in parts[1:]:
        p = re.sub(r'\S*\d\S*', '', part)  # drop tokens containing digits (street numbers, postcodes)
        p = ' '.join(p.split()).strip(' ,')
        if not p or p.lower() in COUNTRIES or (len(p) <= 2 and p.isupper()):
            continue
        city = p
    return venue, city


def _ev_row(e, today, prefix='../events/'):
    date = (e.get('date') or '')[:10]
    d0 = datetime.date.fromisoformat(date)
    end = (e.get('endDate') or '')[:10]
    last = end or date
    pd = '<span class="pd-w">%s</span> <span class="pd-d">%d %s</span>' % (DAYS[d0.weekday()], d0.day, MON3[d0.month - 1])
    if d0.year != today.year:
        pd += '<span class="pd-y"> %d</span>' % d0.year
    if end and end != date:
        d1 = datetime.date.fromisoformat(end)
        pd += '<span class="pd-to"> \u2013 %d %s</span>' % (d1.day, MON3[d1.month - 1])
    if e.get('time'):
        pd += '<span class="pd-t">%s</span>' % tfmt_i(e['time'])
    venue, city = _venue_city(e.get('location') or '')
    pv = '<span class="pv"><span class="pv-v">%s</span>%s</span>' % (E(venue), ('<span class="pv-c">%s</span>' % E(city)) if city else '')
    ex = ' '.join((e.get('excerpt') or '').split())
    pw = E(e['title']) + ('<span class="pe">%s</span>' % E(ex) if ex else '')
    return '<li class="prog-row" data-last="%s"><a class="prog-link" href="%s%s/"> <span class="pd">%s</span> <span class="pw">%s</span> %s</a></li>' % (last, prefix, e['slug'], pd, pw, pv)


def gen_events(d, h):
    """Rebuild the events index from the API: Coming up, Past, year groups and the past count."""
    if d != 'events' or 'id="ev-up"' not in h:
        return h
    today = datetime.date.today()
    def lastd(e):
        return (e.get('endDate') or e.get('date') or '')[:10]
    up = _upcoming(today)
    past = sorted((e for e in EVENTS.values() if e.get('date') and lastd(e) < today.isoformat()),
                  key=lambda e: (e['date'], e.get('time') or ''), reverse=True)
    uplist = ''.join(_ev_row(e, today) for e in up) or '<li class="meta">Nothing announced just now.</li>'
    h = re.sub(r'<ol class="prog" id="ev-up">.*?</ol>', lambda m: '<ol class="prog" id="ev-up">%s</ol>' % uplist, h, count=1, flags=re.S)
    groups = []
    for y in sorted({int(e['date'][:4]) for e in past}, reverse=True):
        rows = ''.join(_ev_row(e, today) for e in past if int(e['date'][:4]) == y)
        groups.append('<h3 class="yr">%d</h3><ol class="prog prog-past">%s</ol>' % (y, rows))
    pastblock = '<ol class="prog prog-past" id="ev-past-new"></ol>' + ''.join(groups)
    h = re.sub(r'<ol class="prog prog-past" id="ev-past-new">.*?(?=</details>)', lambda m: pastblock, h, count=1, flags=re.S)
    h = re.sub(r'Past events <span class="meta">\(\d+\)</span>', lambda m: 'Past events <span class="meta">(%d)</span>' % len(past), h, count=1)
    return h


def gen_works_missing(d, h):
    """Sync this works category page with the API: drop posts no longer published in the
    category, refresh excerpts, add missing posts, update the works count."""
    parts = d.split('/')
    if len(parts) != 2 or parts[0] != 'works' or '<ol class="wlist">' not in h:
        return h
    cat = _sorted(parts[1], 'workCategories')
    live = {p['slug']: p for p in cat}
    dropped = []
    for m in list(re.finditer(r'<li><a href="\.\./\.\./post/([^/]+)/"><span class="wl-t">.*?</a></li>', h, flags=re.S)):
        if m.group(1) not in live:
            h = h.replace(m.group(0), '', 1)
            dropped.append(m.group(1))
    for m in list(re.finditer(r'<li data-y="\d+" data-t="[^"]*"><a href="\.\./\.\./post/([^/]+)/"><span class="wl-t">.*?</a></li>', h, flags=re.S)):
        if m.group(1) not in live:
            h = h.replace(m.group(0), '', 1)
    h = re.sub(r'<li class="wl-year"[^>]*><span class="wl-y">\d+</span><ul>\s*</ul></li>', '', h)
    def _wl_refresh(m):
        p = live.get(m.group(1))
        if not p:
            return m.group(0)
        row = m.group(0)
        ex = E(_excerpt(p, 130))
        if '<span class=wl-ex>' in row:
            return re.sub(r'<span class=wl-ex>.*?</span>', lambda _: '<span class=wl-ex>%s</span>' % ex, row, count=1, flags=re.S)
        return row.replace('</a></li>', '<span class=wl-ex>%s</span></a></li>' % ex)
    h = re.sub(r'<li><a href="\.\./\.\./post/([^/]+)/"><span class="wl-t">.*?</a></li>', _wl_refresh, h, flags=re.S)
    if dropped:
        print('works/%s: dropped %d no-longer-published entries' % (parts[1], len(dropped)))
    h = re.sub(r'<p class=page-sub>\d+ works</p>', lambda m: '<p class=page-sub>%d works</p>' % len(cat), h)
    have = set(re.findall(r'<a href="\.\./\.\./post/([^/]+)/"><span class="wl-t">', h))
    for p in cat:
        if p['slug'] in have or not p.get('publishedAt'):
            continue
        y = int(p['publishedAt'][:4])
        li = '<li><a href="../../post/%s/"><span class="wl-t">%s</span><span class=wl-ex>%s</span></a></li>' % (p['slug'], E(p['title']), E(_excerpt(p, 130)))
        m = re.search(r'<li class="wl-year"[^>]*><span class="wl-y">%d</span><ul>' % y, h)
        if m:
            h = h[:m.end()] + li + h[m.end():]
        else:
            grp = '<li class="wl-year"><span class="wl-y">%d</span><ul>%s</ul></li>' % (y, li)
            pos = None
            for g in re.finditer(r'<li class="wl-year"[^>]*><span class="wl-y">(\d+)</span>', h):
                if int(g.group(1)) < y:
                    pos = g.start(); break
            if pos is None:
                pos = h.index('</ol>', h.index('<ol class="wlist">'))
            h = h[:pos] + grp + h[pos:]
        flat = '<li data-y="%d" data-t="%s"><a href="../../post/%s/"><span class="wl-t">%s</span><span class="wl-yl">%d</span></a></li>' % (y, E(p['title'].lower(), quote=True), p['slug'], E(p['title']), y)
        if '<ol class="wflat" hidden>' in h:
            h = h.replace('<ol class="wflat" hidden>', '<ol class="wflat" hidden>' + flat, 1)
        have.add(p['slug'])
    return h


PAGES = {}
try:
    PAGES = {p['slug']: p for p in api_all('page') if p.get('_status', 'published') == 'published'}
except Exception as ex:
    print('pages API unavailable, using static pages', ex)


def gen_page(d, h):
    """Catalogue and Privacy Policy come from the CMS page content."""
    slug = {'catalogue': 'catalogue', 'privacy-policy': 'privacy-policy'}.get(d)
    p = PAGES.get(slug) if slug else None
    if not p or not p.get('blocks'):
        return h
    body = ''.join(blocks(b['data']['root'].get('children'), d) for b in p['blocks'] if b.get('blockType') == 'richText' and b.get('data'))
    if not body:
        return h
    if d == 'catalogue':
        a = h.index('<div class="prose prose-wide wrap">')
        return h[:a] + '<div class="prose prose-wide wrap">' + body + '</div>' + h[h.index('</main>'):]
    a = h.index('<section class="band"><div class="prose wrap-text">')
    return h[:a] + '<section class="band"><div class="prose wrap-text">' + body + '</div></section>' + h[h.index('</main>'):]


def _upcoming(today):
    def lastd(e):
        return (e.get('endDate') or e.get('date') or '')[:10]
    return sorted((e for e in EVENTS.values() if e.get('date') and lastd(e) >= today.isoformat()),
                  key=lambda e: (e['date'], e.get('time') or ''))


def gen_home(d, h):
    """Latest journal entries, recent recordings and the Coming up list on the home page come from the API."""
    if d != '':
        return h
    m = re.search(r'<section class="wrap band coming".*?</section>', h, flags=re.S)
    if m:
        rows = ''.join(_ev_row(e, datetime.date.today(), './events/') for e in _upcoming(datetime.date.today())) or '<li class="meta">Nothing announced just now.</li>'
        seg = re.sub(r'<ol class="prog">.*?</ol>', lambda _: '<ol class="prog">%s</ol>' % rows, m.group(0), count=1, flags=re.S)
        h = h[:m.start()] + seg + h[m.end():]
    J = _sorted('entries', 'journalCategories')[:3]
    if J:
        cards = ''.join('<article class="jcard"><p class="meta">%s</p><h3 class="jc-title"><a href="./post/%s/">%s</a></h3><p class="jc-ex">%s</p></article>' % (
            '' if p.get('hideDate') else dfmt(p['publishedAt']), p['slug'], E(p['title']), E(_excerpt(p, 220))) for p in J)
        h = re.sub(r'<div class="jgrid">.*?</div></section>', lambda m: '<div class="jgrid">%s</div></section>' % cards, h, count=1, flags=re.S)
    R = _sorted('recordings', 'workCategories')[:4]
    if R:
        items = []
        for p in R:
            imgs = [i for i in (p.get('prefixImages') or []) if isinstance(i, dict)]
            if not imgs and isinstance(p.get('coverAlbumImage'), dict):
                imgs = [p['coverAlbumImage']]
            if not imgs and isinstance(p.get('coverImage'), dict):
                imgs = [p['coverImage']]
            im = img_html(imgs[0], '', '') if imgs else ''
            dt = p.get('prefixReleaseDate') or p.get('publishedAt') or ''
            lab = 'Released %s %s' % (MONTHS[int(dt[5:7]) - 1], dt[:4]) if dt else ''
            items.append('<li class="rec"><a href="./post/%s/"><span class="rec-img">%s</span><span class="rec-t">%s</span><span class="meta">%s</span></a></li>' % (p['slug'], im, E(p['title']), lab))
        h = re.sub(r'<ul class="recs">.*?</ul>', lambda m: '<ul class="recs">%s</ul>' % ''.join(items), h, count=1, flags=re.S)
    return h


def build_ref(d, src):
    h = open(os.path.join(TPL, src)).read()
    h = gen_listing(d, h)
    h = gen_works_missing(d, h)
    h = gen_page(d, h)
    h = gen_home(d, h)
    h = gen_events(d, h)
    write(d, fix_links(localise(h, d), d))


def build_placeholder():
    head, foot = split_tpl('_post.html')
    head = re.sub(r'<title>.*?</title>', '<title>Not built yet | Gavin Bryars</title>', head)
    head = re.sub(r'<meta name="description"[^>]*>', '', head)
    head = re.sub(r'<meta property="og:[^>]*>', '', head)
    main = '<main id="main"><article class="post"><header class="post-head wrap-text"><p class="kicker">Staging preview</p><h1 class="post-title">Not built yet</h1></header><div class="prose wrap-text"><p>This page is part of the live site but is not in this staging preview.</p><p><a href="../../">Back to the home page</a></p></div></article>\n'
    write(PH, fix_links(head + main + foot, PH))


def plain(n):
    if isinstance(n, dict):
        return (n.get('text') or '') + ' '.join(plain(c) for c in n.get('children') or [])
    return ''


def search_index():
    rows = []
    for s, p in POSTS.items():
        cats = [c['name'] for c in (p.get('workCategories') or []) + (p.get('journalCategories') or []) if isinstance(c, dict)]
        body = plain((p.get('content') or {}).get('root') or {}) if p.get('content') else ''
        body = re.sub(r'\s+', ' ', body).strip()[:400]
        yr = (p.get('publishedAt') or '')[:4]
        rows.append([p['title'], 'post/%s/' % s, cats[0] if cats else '', yr, body])
    open(os.path.join(ROOT, 'search-index.js'), 'w').write('window.GB_INDEX=' + json.dumps(rows, ensure_ascii=False, separators=(',', ':')) + ';')


CACHE = os.path.join(HERE, '.cache')


def make_preview(data, dst):
    """Preview copy only for the staging host limit: max 2400px on the long side, JPEG q88. The original stays on the server."""
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(data))
    if im.mode in ('RGBA', 'LA', 'P'):
        im = im.convert('RGBA')
        bg = Image.new('RGB', im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        im = bg
    else:
        im = im.convert('RGB')
    im.thumbnail((2400, 2400), Image.LANCZOS)
    im.save(dst, 'JPEG', quality=88, optimize=True)


def download(name):
    path = media_path(name)
    if path is None:
        return
    dst = os.path.join(ROOT, path)
    if os.path.exists(dst):
        return
    cdst = os.path.join(CACHE, path)
    if os.path.exists(cdst):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(cdst, dst)
        return
    u = API + '/media/file/' + urllib.parse.quote(name)
    for attempt in range(3):
        try:
            data = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=300).read()
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if name in PREVIEW:
                make_preview(data, dst)
            else:
                open(dst, 'wb').write(data)
            os.makedirs(os.path.dirname(cdst), exist_ok=True)
            shutil.copyfile(dst, cdst)
            return
        except Exception as ex:
            err = ex
    print('MEDIA FAILED', name, err)


if __name__ == '__main__':
    shutil.rmtree(ROOT, ignore_errors=True)
    os.makedirs(ROOT)
    shutil.copytree(os.path.join(HERE, 'assets'), ROOT, dirs_exist_ok=True)
    open(os.path.join(ROOT, '.nojekyll'), 'w').write('')
    today = datetime.date.today().isoformat()
    for d, src in REF_PAGES.items(): build_ref(d, src)
    for s in POSTS: build_post(s)
    for s in EVENTS: build_event(s, today)
    build_placeholder()
    search_index()
    tot = sum(NEED.values())
    print('previews', len(PREVIEW), 'audio left out', sum(1 for n in NEED if media_path(n) is None))
    print('pages: sections %d posts %d events %d; media needed %d files, %.1f MB' % (len(REF_PAGES), len(POSTS), len(EVENTS), len(NEED), tot / 1e6))
    over = sorted(NEED.items(), key=lambda kv: -kv[1])
    if tot > BUDGET:
        print('WARNING: media over budget %.0f MB; largest:' % (BUDGET / 1e6), over[:8])
    names = [n for n, _ in over]
    if os.environ.get('SKIP_MEDIA') != '1':
        with ThreadPoolExecutor(6) as ex:
            list(ex.map(download, names))
    miss = [] if MEDIA_BASE else [n for n in names if media_path(n) and not os.path.exists(os.path.join(ROOT, media_path(n)))]
    json.dump({'media': NEED, 'missing_media': miss, 'dead_links': MISSING_LINKS}, open(os.path.join(HERE, 'build-report.json'), 'w'), indent=1)
    print('missing media', len(miss), 'dead links to placeholder', len(MISSING_LINKS), sorted(MISSING_LINKS.items(), key=lambda kv: -kv[1])[:15])
