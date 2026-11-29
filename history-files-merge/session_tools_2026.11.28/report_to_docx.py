"""Single-column html report (doc_to_html.py / process_html_posts.py output) -> .docx with the pictures embedded.

    python3 -I report_to_docx.py <report.html> <out.docx> [--min-side N] [--title T]

textutil drops pictures when it writes docx (PROCESSING_LOGIC 11), so the docx is written directly (stdlib only):
every block (<p>, <section>, <h1>-<h3>, <div>, <br> line) becomes one Word paragraph holding its text and its local
<img> pictures in page order; pictures whose longer side is < N px (default 32: forum attachment icons, smilies)
are left out; wider than 6 inches -> scaled down. Empty paragraphs are dropped. Remote/missing pictures -> stop.
The first paragraph is the title (--title replaces it). Never overwrites <out.docx>. Prints counts.
"""
import html
import os
import re
import struct
import sys
import zipfile
from html.parser import HTMLParser

EMU_PX = 9525
MAX_W = 6 * 914400


def dims(b):
    if b[:8] == b'\x89PNG\r\n\x1a\n':
        return struct.unpack('>II', b[16:24])
    if b[:4] == b'GIF8':
        return struct.unpack('<HH', b[6:10])
    if b[:2] == b'BM':
        w, h = struct.unpack('<ii', b[18:26])
        return w, abs(h)
    if b[:3] == b'\xff\xd8\xff':
        i = 2
        while i < len(b) - 9:
            if b[i] != 0xFF:
                i += 1
                continue
            m = b[i + 1]
            if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack('>HH', b[i + 5:i + 9])
                return w, h
            if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
                i += 2
                continue
            i += 2 + struct.unpack('>H', b[i + 2:i + 4])[0]
    raise ValueError('not an image')


EXT = {b'\x89P': ('png', 'image/png'), b'GI': ('gif', 'image/gif'), b'BM': ('bmp', 'image/bmp'),
       b'\xff\xd8': ('jpeg', 'image/jpeg')}


class P(HTMLParser):
    BLOCK = {'p', 'div', 'section', 'h1', 'h2', 'h3', 'h4', 'li', 'tr', 'blockquote', 'title'}

    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.paras, self.cur, self.skip = base, [], [], 0

    def flush(self):
        if any(k == 'img' or v.strip() for k, v in self.cur):
            self.paras.append(self.cur)
        self.cur = []

    def handle_starttag(self, tag, attrs):
        if tag in ('style', 'script', 'head'):
            self.skip += 1
        elif tag in self.BLOCK or tag == 'br':
            self.flush()
        elif tag == 'img' and not self.skip:
            src = html.unescape(dict(attrs).get('src', ''))
            if re.match(r'^[a-z]+:', src, re.I):
                sys.exit(f'remote picture: {src}')
            self.cur.append(('img', os.path.normpath(os.path.join(self.base, src))))

    def handle_endtag(self, tag):
        if tag in ('style', 'script', 'head'):
            self.skip -= 1
        elif tag in self.BLOCK:
            self.flush()

    def handle_data(self, d):
        if not self.skip:
            self.cur.append(('t', re.sub(r'[ \t\r\n]+', ' ', d)))


def esc(s):
    return html.escape(s, quote=False)


def main():
    a = sys.argv[1:]
    src, out = a[0], a[1]
    min_side = int(a[a.index('--min-side') + 1]) if '--min-side' in a else 32
    title = a[a.index('--title') + 1] if '--title' in a else None
    if os.path.exists(out):
        sys.exit(f'exists: {out}')
    p = P(os.path.dirname(src))
    p.feed(open(src, encoding='utf-8').read())
    p.flush()
    paras = p.paras
    if title:
        paras = [[('t', title)]] + (paras[1:] if paras and all(k == 't' for k, _ in paras[0]) else paras)
    media, rels, body, skipped, n_img = [], [], [], 0, 0
    for k, para in enumerate(paras):
        runs = []
        for kind, v in para:
            if kind == 't':
                if v.strip():
                    runs.append(f'<w:r>{"<w:rPr><w:b/><w:sz w:val=\"32\"/></w:rPr>" if k == 0 else ""}'
                                f'<w:t xml:space="preserve">{esc(v)}</w:t></w:r>')
                continue
            if not os.path.isfile(v):
                sys.exit(f'missing picture: {v}')
            b = open(v, 'rb').read()
            w, h = dims(b)
            if max(w, h) < min_side:
                skipped += 1
                continue
            ext, mime = EXT[b[:2]]
            n_img += 1
            name = f'image{n_img}.{ext}'
            media.append((name, b, ext, mime))
            rid = f'rIdImg{n_img}'
            rels.append(f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                        f'relationships/image" Target="media/{name}"/>')
            cx, cy = w * EMU_PX, h * EMU_PX
            if cx > MAX_W:
                cx, cy = MAX_W, int(cy * MAX_W / cx)
            runs.append(
                '<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
                f'<wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{n_img}" name="Picture {n_img}"/>'
                '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                f'<pic:nvPicPr><pic:cNvPr id="{n_img}" name="{name}"/><pic:cNvPicPr/></pic:nvPicPr>'
                f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
                f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
                '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>'
                '</wp:inline></w:drawing></w:r>')
        if runs:
            body.append('<w:p>' + ''.join(runs) + '</w:p>')
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
           'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
           'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
           '<w:body>' + ''.join(body) +
           '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" '
           'w:left="1440" w:header="720" w:footer="720" w:gutter="0"/></w:sectPr></w:body></w:document>')
    exts = sorted({(e, m) for _, _, e, m in media})
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          + ''.join(f'<Default Extension="{e}" ContentType="{m}"/>' for e, m in exts) +
          '<Override PartName="/word/document.xml" '
          'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                 'officeDocument" Target="word/document.xml"/></Relationships>')
    doc_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                + ''.join(rels) + '</Relationships>')
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', ct)
        z.writestr('_rels/.rels', root_rels)
        z.writestr('word/document.xml', doc)
        z.writestr('word/_rels/document.xml.rels', doc_rels)
        for name, b, _, _ in media:
            z.writestr(f'word/media/{name}', b)
    print(f'paragraphs {len(body)} | pictures embedded {n_img} | left out (< {min_side} px) {skipped} -> {out}')


if __name__ == '__main__':
    main()
