#!/usr/bin/env python3
"""Woven Thread, step 2: 'Weave your own thread'.
Builds one public page per APPROVED thread (RTDB /wp, written only from Zo's Loom), its preview card,
the Tapestry page, and adds them to sitemap.xml, feed.xml and llms.txt.

  python3 weave.py local OUTDIR   -> write into a full site folder (used by seo/deploy_webapp.sh)
  python3 weave.py action         -> GitHub Action: clone the LIVE woventhread.web.app version, swap in the
                                     thread files, release; ping IndexNow; buzz Zo for newly woven threads.
The threads' own words are written exactly as they are stored (HTML-escaped only).
"""
import base64, datetime, gzip, hashlib, html, io, json, os, re, sys, time, urllib.parse, urllib.request

SITE = 'https://woventhread.web.app'
DB = 'https://threads-he-wove-default-rtdb.firebaseio.com'
NTFY = 'https://ntfy.sh/zoe-9khy4dvh53t30q9f'
INDEXNOW_KEY = 'e77825e05b2bc52d7b7065d00c0e2dba'
HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(HERE, 'fonts')
KIND = {'dream': ('🌙', 'Dream'), 'vision': ('👁️', 'Vision'), 'sign': ('✨', 'Sign'), 'testimony': ('🕊️', 'Testimony')}
UA = {'User-Agent': 'woven-loom/1.0'}


def esc(s):
    return html.escape(s or '', quote=True)


def get(url, token=None):
    h = dict(UA)
    if token:
        h['Authorization'] = 'Bearer ' + token
    return urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60).read()


def load_threads():
    d = json.loads(get(DB + '/wp.json') or b'null') or {}
    out = []
    for slug, t in d.items():
        if not isinstance(t, dict) or not re.match(r'^[a-z0-9-]{3,90}$', slug):
            continue
        if not t.get('title') or not t.get('story'):
            continue
        t = dict(t)
        t['slug'] = slug
        out.append(t)
    out.sort(key=lambda t: t.get('approved') or 0, reverse=True)
    if out:
        ph = json.loads(get(DB + '/wph.json') or b'null') or {}
        for t in out:
            if isinstance(ph.get(t['slug']), str):
                t['photo'] = ph[t['slug']]
    return out


def story_html(s):
    s = (s or '').replace('\r\n', '\n').replace('\r', '\n').strip('\n')
    paras = re.split(r'\n\s*\n', s)
    return '\n'.join('<p>' + esc(p).replace('\n', '<br>') + '</p>' for p in paras if p.strip())


def plain(s):
    return re.sub(r'\s+', ' ', s or '').strip()


def short(s, n):
    s = plain(s)
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(' ', 1)[0]
    return cut.rstrip(',;:.') + '…'


def when_text(t):
    k = KIND.get(t.get('kind'), KIND['testimony'])[1]
    d = plain(t.get('date'))
    if d and t.get('dateKind') == 'about':
        return '%s · about %s' % (k, d)
    if d:
        return '%s · %s' % (k, d)
    return k


def iso(ms):
    try:
        return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    except Exception:
        return datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


def rfc(ms):
    try:
        return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime('%a, %d %b %Y %H:%M:%S +0000')
    except Exception:
        return datetime.datetime.utcnow().strftime('%a, %d %b %Y %H:%M:%S +0000')


SHARE_JS = r'''<script>
(function(){
  var u=location.origin+location.pathname, t=document.title;
  function done(b,msg){var o=b.textContent;b.textContent=msg;setTimeout(function(){b.textContent=o},2200)}
  document.querySelectorAll('[data-share]').forEach(function(b){
    b.addEventListener('click',function(){
      var d={title:t,text:b.getAttribute('data-text')||'',url:u};
      if(navigator.share){navigator.share(d).catch(function(){});return}
      try{navigator.clipboard.writeText(u).then(function(){done(b,'Link copied \u2714')},function(){prompt('Copy this link',u)})}catch(e){prompt('Copy this link',u)}
    });
  });
})();
</script>'''


def head(title, desc, url, image, ld, ogtype='article', robots='index, follow, max-image-preview:large, max-snippet:-1', imgw=1200, imgh=630):
    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{url}">
<meta name="robots" content="{robots}">
<meta name="theme-color" content="#130f0b">
<meta property="og:type" content="{ogtype}">
<meta property="og:site_name" content="Woven Thread">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{image}">
<meta property="og:image:width" content="{imgw}">
<meta property="og:image:height" content="{imgh}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="{image}">
<link rel="icon" href="/icon-32.png" sizes="32x32">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="alternate" type="application/rss+xml" title="Woven Thread" href="{SITE}/feed.xml">
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False, separators=(',', ':'))}</script>
<link rel="stylesheet" href="/testimony/wt.css">
<link rel="stylesheet" href="/weave/weave.css?v=2">
</head>
'''


def thread_page(t, stamp):
    slug = t['slug']
    url = '%s/thread/%s' % (SITE, slug)
    name = plain(t.get('name')) or 'A friend'
    title_plain = plain(t['title'])
    em, kname = KIND.get(t.get('kind'), KIND['testimony'])
    title = '%s · woven by %s · Woven Thread' % (title_plain, name)
    desc = short(t['story'], 155)
    image = '%s/thread/%s/card.png?v=%s' % (SITE, slug, stamp)
    vref, vtext = plain(t.get('verseRef')), (t.get('verseText') or '').strip()
    ld = [{
        '@context': 'https://schema.org', '@type': 'Article', 'headline': title_plain[:110], 'description': desc,
        'url': url, 'mainEntityOfPage': url, 'image': image, 'inLanguage': 'en',
        'datePublished': iso(t.get('approved')), 'author': {'@type': 'Person', 'name': name},
        'genre': 'Christian testimony', 'articleSection': kname,
        'isPartOf': {'@type': 'WebSite', '@id': SITE + '/#website', 'name': 'Woven Thread', 'url': SITE + '/'},
        'keywords': 'Christian testimony, %s, God, Jesus, faith, Bible' % kname.lower()
    }, {
        '@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'Woven Thread', 'item': SITE + '/'},
            {'@type': 'ListItem', 'position': 2, 'name': 'The Tapestry', 'item': SITE + '/tapestry'},
            {'@type': 'ListItem', 'position': 3, 'name': title_plain[:110], 'item': url}]
    }]
    photo = ''
    if t.get('hasPhoto'):
        photo = '<figure class="wv-photo"><img src="/thread/%s/photo.jpg?v=%s" alt="%s" loading="lazy"></figure>' % (slug, stamp, esc('Photo shared by %s with "%s"' % (name, title_plain)))
    verse = ''
    if vref or vtext:
        verse = '<aside class="wv-verse"><div class="wv-vk">📜 The verse on my heart</div>%s%s</aside>' % (
            ('<blockquote>' + esc(vtext).replace('\n', '<br>') + '</blockquote>') if vtext else '',
            ('<cite>' + esc(vref) + '</cite>') if vref else '')
    share_text = '%s, a %s woven into Woven Thread' % (title_plain, kname.lower())
    body = f'''<body class="wv-page">
<div class="wrap">
<nav class="top"><a class="brand" href="/">🧵 Woven Thread</a><a href="/tapestry">The Tapestry</a></nav>
<article class="entry wv-thread" id="thread">
<header>
<p class="date">{em} {esc(when_text(t))}</p>
<h1>{esc(title_plain)}</h1>
<p class="wv-by">A thread woven in by <b>{esc(name)}</b></p>
<button type="button" class="wv-share-top" data-share data-text="{esc(share_text)}">📤 Share</button>
</header>
<div class="inside wv-story">
{story_html(t['story'])}
</div>
{photo}
{verse}
</article>
<section class="wv-who">
<h2>Who else needs to see this? 💛</h2>
<p>Send {esc(name)}'s thread to someone who needs a reminder that God still speaks and still moves.</p>
<button type="button" class="btn wv-share" data-share data-text="{esc(share_text)}">📤 Share this thread</button>
</section>
<div class="home wv-links"><a class="btn" href="/testimony">📖 Read Zoë's testimony</a><a class="btn soft" href="/tapestry">🧵 See the whole Tapestry</a><a class="btn soft" href="/weave/">✍️ Weave your own thread</a></div>
<footer><a href="/">Woven Thread</a> · <a href="/testimony">Zoë's story</a> · <a href="/tapestry">The Tapestry</a></footer>
</div>
{SHARE_JS}
</body>
</html>
'''
    return head(title, desc, url, image, ld) + body


def heart_list(testimony_index_html):
    m = re.search(r'<ul class="list">(.*?)</ul>', testimony_index_html or '', re.S)
    return m.group(1).strip() if m else ''


def tapestry_page(threads, heart, stamp):
    url = SITE + '/tapestry'
    desc = 'The Tapestry: my own testimony at the heart, with the dreams, visions, signs and testimonies other believers have woven in beside it.'
    cards = []
    for t in threads:
        em, kname = KIND.get(t.get('kind'), KIND['testimony'])
        vref = plain(t.get('verseRef'))
        cards.append('<li><a href="/thread/%s"><b>%s</b><small>%s %s · woven by %s</small><span>%s</span>%s</a></li>' % (
            t['slug'], esc(plain(t['title'])), em, esc(when_text(t)), esc(plain(t.get('name')) or 'A friend'),
            esc(short(t['story'], 160)), ('<i>📜 ' + esc(vref) + '</i>') if vref else ''))
    if cards:
        threads_html = '<ul class="list wv-list">\n' + '\n'.join(cards) + '\n</ul>'
    else:
        threads_html = '<p class="wv-empty">The first threads are being woven in now. Yours could be one of them 🕊️</p>'
    ld = {'@context': 'https://schema.org', '@type': 'CollectionPage', 'name': 'The Tapestry · Woven Thread', 'url': url, 'description': desc,
          'isPartOf': {'@type': 'WebSite', '@id': SITE + '/#website', 'name': 'Woven Thread', 'url': SITE + '/'},
          'hasPart': [{'@type': 'Article', 'headline': plain(t['title'])[:110], 'url': '%s/thread/%s' % (SITE, t['slug']),
                       'author': {'@type': 'Person', 'name': plain(t.get('name')) or 'A friend'}} for t in threads]}
    body = f'''<body class="wv-page">
<div class="wrap">
<nav class="top"><a class="brand" href="/">🧵 Woven Thread</a><a href="/weave/">Weave your thread</a></nav>
<header class="wv-taphead"><p class="date">🧵 The Tapestry</p><h1>Every thread, woven together</h1><p class="sub">At the heart of it is my own story, the threads He wove through my life. Around it are the threads other believers have woven in: their dreams, visions, signs and testimonies, each in their own words.</p></header>
<section class="wv-heart"><h2>💛 The heart of the Tapestry: my story</h2>
<ul class="list">
{heart}
</ul>
<div class="home"><a class="btn" href="/">📖 Read my whole story</a></div>
</section>
<section class="wv-woven"><h2>🧵 Threads woven in</h2>
{threads_html}
</section>
<section class="wv-who"><h2>Has God shown you something? 🕊️</h2><p>Weave your own thread in beside mine: a dream, a vision, a sign or your testimony. You'll get your own page to share with your people.</p><a class="btn wv-share" href="/weave/">✍️ Weave your thread</a></section>
<footer><a href="/">Woven Thread</a> · <a href="/testimony">My story, entry by entry</a></footer>
</div>
</body>
</html>
'''
    return head('The Tapestry: testimonies woven together · Woven Thread', desc, url, SITE + '/og-woven.jpg', ld, ogtype='website') + body


# ---------- preview card (Open Graph image) ----------
EMOJI = re.compile('[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D\U000E0000-\U000E007F]')


def _font(name, size, var=None):
    from PIL import ImageFont
    f = ImageFont.truetype(os.path.join(FONTS, name), size)
    if var:
        try:
            f.set_variation_by_name(var)
        except Exception:
            pass
    return f


def _wrap(draw, text, font, width, maxlines):
    words, lines, cur = text.split(), [], ''
    for w in words:
        test = (cur + ' ' + w).strip()
        if draw.textlength(test, font=font) <= width:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > maxlines:
        lines = lines[:maxlines]
        last = lines[-1]
        while last and draw.textlength(last + '…', font=font) > width:
            last = last.rsplit(' ', 1)[0] if ' ' in last else last[:-1]
        lines[-1] = last.rstrip(',;:.') + '…'
    return lines


def card_png(t, bg_bytes=None):
    from PIL import Image, ImageDraw, ImageFilter, ImageEnhance
    W, H = 1200, 630
    if bg_bytes:
        bg = Image.open(io.BytesIO(bg_bytes)).convert('RGB').resize((W, H))
        bg = bg.filter(ImageFilter.GaussianBlur(6))
        bg = ImageEnhance.Brightness(bg).enhance(0.32)
    else:
        bg = Image.new('RGB', (W, H), (19, 15, 11))
    ov = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    for r in range(520, 0, -8):
        a = int(70 * (1 - r / 520))
        od.ellipse((W / 2 - r * 1.6, H * 0.42 - r, W / 2 + r * 1.6, H * 0.42 + r), fill=(246, 201, 111, a // 6))
    im = Image.alpha_composite(bg.convert('RGBA'), ov)
    d = ImageDraw.Draw(im)
    gold, cream, soft = (246, 201, 111), (255, 236, 205), (233, 214, 184)
    d.rectangle((26, 26, W - 26, H - 26), outline=gold + (150,), width=2)
    d.rectangle((36, 36, W - 36, H - 36), outline=gold + (60,), width=1)
    k = KIND.get(t.get('kind'), KIND['testimony'])[1].upper()
    small = _font('CormorantGaramond.ttf', 26, 'Bold')
    lab = 'WOVEN THREAD  ·  A %s WOVEN IN' % k
    d.text(((W - d.textlength(lab, font=small)) / 2, 70), lab, font=small, fill=gold)
    title = EMOJI.sub('', plain(t['title'])).strip() or 'A thread woven in'
    for size in (72, 64, 58, 52, 46):
        tf = _font('CormorantGaramond.ttf', size, 'SemiBold')
        lines = _wrap(d, title, tf, W - 190, 3)
        if len(lines) <= 2 or size == 46:
            break
    y = 128
    for ln in lines:
        d.text(((W - d.textlength(ln, font=tf)) / 2, y), ln, font=tf, fill=cream)
        y += int(size * 1.12)
    y += 14
    d.line((W / 2 - 70, y, W / 2 + 70, y), fill=gold, width=2)
    y += 26
    vtext = EMOJI.sub('', plain(t.get('verseText'))).strip()
    vref = EMOJI.sub('', plain(t.get('verseRef'))).strip()
    vf = _font('CormorantGaramond-Italic.ttf', 34, 'Medium')
    if vtext:
        vl = _wrap(d, '\u201c' + vtext + '\u201d', vf, W - 240, 3)
        for ln in vl:
            d.text(((W - d.textlength(ln, font=vf)) / 2, y), ln, font=vf, fill=soft)
            y += 42
    elif not vref:
        vl = _wrap(d, short(EMOJI.sub('', t['story']), 170), vf, W - 240, 3)
        for ln in vl:
            d.text(((W - d.textlength(ln, font=vf)) / 2, y), ln, font=vf, fill=soft)
            y += 42
    if vref:
        rf = _font('CormorantGaramond.ttf', 32, 'Bold')
        d.text(((W - d.textlength(vref, font=rf)) / 2, y + 6), vref, font=rf, fill=gold)
    by = _font('Caveat.ttf', 44, 'SemiBold')
    name = EMOJI.sub('', plain(t.get('name'))).strip() or 'a friend'
    bl = 'woven by %s' % name
    d.text(((W - d.textlength(bl, font=by)) / 2, H - 132), bl, font=by, fill=cream)
    sf = _font('CormorantGaramond.ttf', 26, 'Bold')
    s = 'woventhread.web.app'
    d.text(((W - d.textlength(s, font=sf)) / 2, H - 76), s, font=sf, fill=gold)
    out = io.BytesIO()
    im.convert('RGB').save(out, 'PNG', optimize=True)
    return out.getvalue()


def photo_jpg(t):
    p = t.get('photo') or ''
    if not p.startswith('data:image/jpeg;base64,'):
        return None
    try:
        return base64.b64decode(p.split(',', 1)[1])
    except Exception:
        return None


# ---------- sitemap / feed / llms ----------
def patch_sitemap(sm, threads):
    sm = re.sub(r'\s*<url><loc>%s/(?:thread/[^<]*|tapestry)</loc>.*?</url>' % re.escape(SITE), '', sm, flags=re.S)
    today = datetime.date.today().isoformat()
    add = ['  <url><loc>%s/tapestry</loc><lastmod>%s</lastmod><changefreq>daily</changefreq><priority>0.8</priority></url>' % (SITE, today)]
    for t in threads:
        add.append('  <url><loc>%s/thread/%s</loc><lastmod>%s</lastmod><changefreq>monthly</changefreq><priority>0.6</priority>\n    <image:image><image:loc>%s/thread/%s/card.png</image:loc></image:image>\n  </url>' % (
            SITE, t['slug'], iso(t.get('approved'))[:10], SITE, t['slug']))
    return sm.replace('</urlset>', '\n'.join(add) + '\n</urlset>')


def patch_feed(feed, threads):
    feed = re.sub(r'\s*<item>(?:(?!</item>).)*?<link>%s/thread/[^<]*</link>.*?</item>' % re.escape(SITE), '', feed, flags=re.S)
    items = []
    for t in threads:
        u = '%s/thread/%s' % (SITE, t['slug'])
        items.append('<item>\n<title>%s</title>\n<link>%s</link>\n<guid isPermaLink="true">%s</guid>\n<description>%s</description>\n<pubDate>%s</pubDate>\n<media:content url="%s/thread/%s/card.png" medium="image"/>\n</item>' % (
            esc('%s (woven in by %s)' % (plain(t['title']), plain(t.get('name')) or 'a friend')), u, u, esc(short(t['story'], 300)), rfc(t.get('approved')), SITE, t['slug']))
    if not items:
        return feed
    i = feed.find('<item>')
    if i < 0:
        i = feed.find('</channel>')
    return feed[:i] + '\n'.join(items) + '\n' + feed[i:]


def patch_llms(ll, threads):
    ll = re.split(r'\n## Threads woven in by others\n', ll)[0].rstrip('\n')
    out = [ll, '', '## Threads woven in by others', '', '- [The Tapestry: every thread together](%s/tapestry)' % SITE]
    for t in threads:
        out.append('- [%s](%s/thread/%s) by %s: %s' % (plain(t['title']), SITE, t['slug'], plain(t.get('name')) or 'a friend', short(t['story'], 140)))
    return '\n'.join(out) + '\n'


def build_files(threads, testimony_index, sitemap, feed, llms, bg):
    stamp = hashlib.sha1(json.dumps([[t['slug'], t.get('approved'), t['title'], t['story'], t.get('verseRef'), t.get('verseText'), t.get('name')] for t in threads]).encode()).hexdigest()[:8]
    files = {}
    for t in threads:
        ph = photo_jpg(t)
        t['hasPhoto'] = bool(ph)
        if ph:
            files['/thread/%s/photo.jpg' % t['slug']] = ph
        files['/thread/%s/index.html' % t['slug']] = thread_page(t, stamp).encode()
        files['/thread/%s/card.png' % t['slug']] = card_png(t, bg)
    files['/tapestry/index.html'] = tapestry_page(threads, heart_list(testimony_index), stamp).encode()
    files['/sitemap.xml'] = patch_sitemap(sitemap, threads).encode()
    files['/feed.xml'] = patch_feed(feed, threads).encode()
    files['/llms.txt'] = patch_llms(llms, threads).encode()
    return files


def local(outdir):
    threads = load_threads()
    rd = lambda p: open(os.path.join(outdir, p.lstrip('/')), encoding='utf-8').read()
    bgp = os.path.join(outdir, 'og-woven.jpg')
    bg = open(bgp, 'rb').read() if os.path.exists(bgp) else None
    files = build_files(threads, rd('/testimony/index.html'), rd('/sitemap.xml'), rd('/feed.xml'), rd('/llms.txt'), bg)
    for p, b in files.items():
        fp = os.path.join(outdir, p.lstrip('/'))
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        open(fp, 'wb').write(b)
    print('weave: %d thread pages + tapestry + sitemap/feed/llms' % len(threads))


# ---------- GitHub Action: clone live version, swap thread files, release ----------
def sa_token(sa, scopes):
    from google.oauth2 import service_account
    import google.auth.transport.requests
    c = service_account.Credentials.from_service_account_info(sa, scopes=scopes)
    c.refresh(google.auth.transport.requests.Request())
    return c.token


def api(method, url, token, body=None, ctype='application/json', raw=False):
    data = body if raw else (json.dumps(body).encode() if body is not None else None)
    h = {'Authorization': 'Bearer ' + token, 'Content-Type': ctype}
    r = urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h, method=method), timeout=120)
    t = r.read()
    return json.loads(t) if t and not raw else t


def deploy(files, token, site='woventhread'):
    H = 'https://firebasehosting.googleapis.com/v1beta1'
    rel = api('GET', '%s/sites/%s/releases?pageSize=1' % (H, site), token)['releases'][0]
    src = rel['version']['name']
    op = api('POST', '%s/sites/%s/versions:clone' % (H, site), token, {
        'sourceVersion': src, 'finalize': False,
        'exclude': {'regexes': ['^/thread/', '^/tapestry/', '^/sitemap\\.xml$', '^/feed\\.xml$', '^/llms\\.txt$']}})
    for _ in range(90):
        if op.get('done'):
            break
        time.sleep(2)
        op = api('GET', '%s/%s' % (H, op['name']), token)
    if 'error' in op or not op.get('done'):
        raise SystemExit('clone failed: %s' % op)
    ver = op['response']['name']
    gz, hashes = {}, {}
    for p, b in files.items():
        z = gzip.compress(b, mtime=0)
        h = hashlib.sha256(z).hexdigest()
        gz[h] = z
        hashes[p] = h
    pf = api('POST', '%s/%s:populateFiles' % (H, ver), token, {'files': hashes})
    for h in pf.get('uploadRequiredHashes', []):
        api('POST', pf['uploadUrl'] + '/' + h, token, gz[h], ctype='application/octet-stream', raw=True)
    api('PATCH', '%s/%s?update_mask=status' % (H, ver), token, {'status': 'FINALIZED'})
    api('POST', '%s/sites/%s/releases?versionName=%s' % (H, site, urllib.parse.quote(ver, safe='/')), token,
        {'message': 'weave: %d threads' % sum(1 for p in files if p.endswith('/index.html') and p.startswith('/thread/'))})
    return src, ver


def action():
    sa = json.loads(os.environ['GOOGLE_SA'])
    force = os.environ.get('FORCE') == '1'
    threads = load_threads()
    sig = hashlib.sha1(json.dumps(sorted([[t['slug'], t.get('approved'), t['title'], t['story'], t.get('name'), t.get('verseRef'), t.get('verseText'), bool(t.get('photo'))] for t in threads])).encode()).hexdigest()
    built = json.loads(get(DB + '/wcf/built.json') or b'null') or {}
    if built.get('sig') == sig and not force:
        print('nothing new to weave (%d threads)' % len(threads))
        google_flag(sa)
        return
    live = lambda p: get(SITE + p + ('&' if '?' in p else '?') + 'nc=%d' % time.time()).decode('utf-8')
    files = build_files(threads, live('/testimony/index.html'), live('/sitemap.xml'), live('/feed.xml'), live('/llms.txt'), get(SITE + '/og-woven.jpg'))
    tok = sa_token(sa, ['https://www.googleapis.com/auth/firebase.hosting', 'https://www.googleapis.com/auth/cloud-platform'])
    src, ver = deploy(files, tok)
    print('released', ver, 'from', src, 'files', len(files))
    # check the pages really serve before buzzing anyone
    time.sleep(8)
    ok = []
    for t in threads:
        try:
            if t['title'].strip()[:20] and esc(plain(t['title']))[:20] in get('%s/thread/%s?nc=%d' % (SITE, t['slug'], time.time())).decode('utf-8'):
                ok.append(t['slug'])
        except Exception as e:
            print('not live yet', t['slug'], e)
    prev = set((built.get('slugs') or '').split(',')) - {''}
    new = [t for t in threads if t['slug'] in ok and t['slug'] not in prev]
    # IndexNow (Bing and friends)
    urls = [SITE + '/tapestry'] + ['%s/thread/%s' % (SITE, s) for s in ok]
    try:
        req = urllib.request.Request('https://api.indexnow.org/indexnow', data=json.dumps({'host': 'woventhread.web.app', 'key': INDEXNOW_KEY, 'keyLocation': '%s/%s.txt' % (SITE, INDEXNOW_KEY), 'urlList': urls}).encode(), headers={'Content-Type': 'application/json; charset=utf-8'})
        print('IndexNow', urllib.request.urlopen(req, timeout=30).status)
    except Exception as e:
        print('IndexNow error', e)
    dbt = sa_token(sa, ['https://www.googleapis.com/auth/firebase.database', 'https://www.googleapis.com/auth/userinfo.email'])
    allok = len(ok) == len(threads)
    body = {'sig': sig if allok else 'retry', 'slugs': ','.join(ok), 'at': int(time.time() * 1000), 'version': ver}
    urllib.request.urlopen(urllib.request.Request(DB + '/wcf/built.json?access_token=' + dbt, data=json.dumps(body).encode(), method='PUT'), timeout=30)
    print('woven:', ','.join(ok) or '(none)', 'new:', ','.join(t['slug'] for t in new) or '(none)')
    google_flag(sa)


def google_flag(sa):
    # turn the 'Continue with Google' button on by itself once Google sign-in is switched on for the project
    try:
        tok = sa_token(sa, ['https://www.googleapis.com/auth/cloud-platform'])
        r = json.loads(urllib.request.urlopen(urllib.request.Request('https://identitytoolkit.googleapis.com/admin/v2/projects/threads-he-wove/defaultSupportedIdpConfigs/google.com', headers={'Authorization': 'Bearer ' + tok, 'x-goog-user-project': 'threads-he-wove'}), timeout=30).read())
        on = bool(r.get('enabled'))
    except Exception as e:
        print('google check:', e)
        on = False
    try:
        dbt = sa_token(sa, ['https://www.googleapis.com/auth/firebase.database', 'https://www.googleapis.com/auth/userinfo.email'])
        urllib.request.urlopen(urllib.request.Request(DB + '/wcf/google.json?access_token=' + dbt, data=json.dumps(on).encode(), method='PUT'), timeout=30)
        print('google sign-in on:', on)
    except Exception as e:
        print('flag error', e)


if __name__ == '__main__':
    if len(sys.argv) >= 3 and sys.argv[1] == 'local':
        local(sys.argv[2])
    elif len(sys.argv) >= 2 and sys.argv[1] == 'action':
        action()
    else:
        print(__doc__)
