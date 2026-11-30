"""Move the pages of new layout-A roots into the routed library (PROCESSING_LOGIC 6.1 mechanics, 6.2 append).

    python3 route_new_into_library.py <assign.tsv> <src base> <backup dir> [--go]

assign.tsv: root, output (relative to <src base>/<root>), kind (html | txt:<topic>), target_root (relative to
<MC>/html, e.g. locations/港澳 or mcjt-total; for txt = the html root whose summary gets the row), basis, top_scores.
MC = DD/mc_2026.11.19.

html: copied to <target>/reports/<name> (clash, NFC/lower/no-space -> '<stem> (<root>).html'); images copied into
  <target>/images/<target name>/ (same name + same bytes reused, other bytes -> '<root>__<name>'); <img src> rewritten
  relative (html.escape, never percent-encoded).
txt (library layout since 2026-11-28): a series topic (a file in MC/txt/series, or one of SERIES_TOPICS) is appended to
  MC/txt/series/<topic>.txt with a series manifest row (part, title, '<root>／<file>', '', '', start, end, chars);
  any other topic (a region, 待定义) to MC/txt/locations/<topic>.txt with (no, <file>, start, end, chars); a leading
  'mc_' in the topic is ignored. Append = old.rstrip('\\n') + '\\n\\n' + story + '\\n'; a missing file is created with
  the right manifest header. Every story also gets a MC/txt/routing_report.csv row (no, '<root>／<file>', topic, basis,
  top_scores).
CSV rows (summary + images manifest of each source root) move to the target root's CSVs: 'page' / 'source_file'
  get the zip folder in front ('<root>/…'); 'output' is re-resolved and written relative to the target CSV; rows are
  padded to the target header (note column). A summary row goes with the page (or txt story) its output names;
  unsupported rows (no output) go to $HFM_UNROUTED (default mcjt-total, the unrouted mc root since 2026-11-27); a manifest row goes with the page whose '_files' folder it came
  from. Target CSVs and txt files are backed up first; target folders that do not exist yet are created with the
  source headers + 'note'. Nothing in the source roots is changed.
"""
import csv
import html
import io
import os
import re
import shutil
import sys
import unicodedata
import filecmp

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hfm_config import DD, DL  # noqa: E402

MC = os.path.join(DD, 'mc_2026.11.19')
HT = os.path.join(MC, 'html')
TXT = os.path.join(MC, 'txt')
SERIES_TOPICS = {'大盗贼', '十里洋场', '十里洋场杯', '十里洋场杯决赛', '学生妹', '母女', 'Redarmy', '刺桐花落', '松兰山海',
                 '上海狼在俄罗斯', '王牌写手', '沧桑的情人'}
LOC_HEADER = ['no', 'file', 'start_line', 'end_line', 'chars']
SERIES_HEADER = ['part', 'title', 'source_file', 'source_start_line', 'source_end_line', 'start_line', 'end_line', 'chars']


def txt_topic(topic):
    return topic[3:] if topic.startswith('mc_') else topic


def is_series(topic):
    t = txt_topic(topic)
    return t in SERIES_TOPICS or os.path.exists(os.path.join(TXT, 'series', t + '.txt'))


def txt_file(topic):
    t = txt_topic(topic)
    return os.path.join(TXT, 'series' if is_series(t) else 'locations', t + '.txt')
IMG_SRC = re.compile(r'(<img[^>]*?\ssrc=")([^"]+)(")', re.I)
UNROUTED = os.environ.get('HFM_UNROUTED', 'mcjt-total')   # root for rows with no output (unsupported pages)


def key(s):
    return re.sub(r'\s+', '', unicodedata.normalize('NFC', s).lower())


def nfc(p):
    return unicodedata.normalize('NFC', os.path.normpath(p))


def load_csv(p):
    data = open(p, 'rb').read()
    bom = data.startswith(b'\xef\xbb\xbf')
    text = data.decode('utf-8-sig')
    eol = '\r\n' if '\r\n' in text else '\n'
    rows = list(csv.reader(io.StringIO(text, newline='')))

    def dump(rs):
        buf = io.StringIO()
        csv.writer(buf, lineterminator=eol).writerows(rs)
        return (b'\xef\xbb\xbf' if bom else b'') + buf.getvalue().encode('utf-8')
    return rows, dump


def main():
    assign_p, base, backup = sys.argv[1:4]
    go = '--go' in sys.argv
    if go and os.path.exists(backup) and os.listdir(backup) and not os.path.isdir(os.path.join(backup, 'library')):
        pass
    A = [l.split('\t') for l in open(assign_p, encoding='utf-8').read().splitlines()[1:] if l.strip()]
    # every root under <src base> with a summary CSV, also roots whose pages were all removed as duplicates
    roots = sorted({a[0] for a in A} | {d for d in os.listdir(base) if os.path.isfile(os.path.join(base, d, f'{d}_summary.csv'))})
    tdir = lambda t: os.path.join(HT, t)
    tname = lambda t: os.path.basename(t)

    # ---------- plan pages
    page_new = {}          # src page abs -> (target, new abs)
    img_new = {}           # (src img abs, target) -> new abs
    copies = []            # (src, dst) image copies
    writes = []            # (dst page, text)
    names = {}             # target -> set of keys taken
    img_taken = {}         # target -> {name: src path or existing}
    txt_assign = {}
    for root, out, kind, target, basis, top in A:
        p = nfc(os.path.join(base, root, out))
        if kind.startswith('txt:'):
            txt_assign[p] = (kind[4:], target, basis, top, root)
            continue
        T = tdir(target)
        if T not in names:
            names[T] = {key(f) for f in os.listdir(os.path.join(T, 'reports'))} if os.path.isdir(T) else set()
            idir = os.path.join(T, 'images', tname(target))
            img_taken[T] = {key(f): os.path.join(idir, f) for f in os.listdir(idir)} if os.path.isdir(idir) else {}   # case/NFC-insensitive
        nm = os.path.basename(p)
        if key(nm) in names[T]:
            st, ext = os.path.splitext(nm)
            nm = f'{st} ({root}){ext}'
            assert key(nm) not in names[T], nm
        names[T].add(key(nm))
        dst = os.path.join(T, 'reports', nm)
        idir = os.path.join(T, 'images', tname(target))
        t = open(p, encoding='utf-8').read()

        def sub(m):
            v = html.unescape(m.group(2))
            q = nfc(os.path.join(os.path.dirname(p), v))
            if (q, T) not in img_new:
                n = os.path.basename(q)
                for cand in (n, f'{root}__{n}'):
                    if key(cand) not in img_taken[T]:
                        img_taken[T][key(cand)] = q
                        img_new[(q, T)] = os.path.join(idir, cand)
                        copies.append((q, os.path.join(idir, cand)))
                        break
                    other_path = img_taken[T][key(cand)]
                    if filecmp.cmp(q, other_path, shallow=False) and os.path.basename(other_path) == cand:
                        img_new[(q, T)] = os.path.join(idir, cand)
                        break
                else:
                    sys.exit(f'image name clash twice: {q} in {T}')
            rel = os.path.relpath(img_new[(q, T)], os.path.join(T, 'reports'))
            return m.group(1) + html.escape(rel, quote=True) + m.group(3)
        writes.append((dst, IMG_SRC.sub(sub, t)))
        page_new[p] = (target, dst)

    # ---------- plan txt appends
    txt_plan = {}          # topic -> list of (root, file name, text, basis, top)
    for p, (topic, target, basis, top, root) in txt_assign.items():
        text = open(p, encoding='utf-8').read().strip('\n')
        txt_plan.setdefault(topic, []).append((root, os.path.basename(p), text, basis, top))

    # ---------- plan CSV rows
    add_summary, add_manifest = {}, {}       # target -> rows (as dicts)
    headers = {}
    owner_target = {}                         # (root, page stem key) -> target
    problems = []
    for root in roots:
        R = os.path.join(base, root)
        rows = list(csv.DictReader(open(os.path.join(R, f'{root}_summary.csv'), encoding='utf-8-sig', newline='')))
        if rows:
            headers.setdefault('summary', list(rows[0].keys()))
        for r in rows:
            o = r['output']
            tgt = UNROUTED
            newo = ''
            if o:
                q = nfc(os.path.join(R, o))
                if q in page_new:
                    tgt, dst = page_new[q]
                    newo = os.path.relpath(dst, tdir(tgt))
                elif q in txt_assign:
                    topic, tgt = txt_assign[q][0], txt_assign[q][1]
                    newo = os.path.relpath(txt_file(topic), tdir(tgt))
                elif q.startswith(nfc(HT) + os.sep) and os.path.isfile(q):      # duplicate of a library page
                    tgt = os.path.relpath(q, HT).split(os.sep)
                    tgt = '/'.join(tgt[:2]) if tgt[0] in ('locations', 'topics', 'merges') else tgt[0]   # mcjt-total sits at depth 1
                    newo = os.path.relpath(q, tdir(tgt))
                elif os.path.isfile(q) and q.startswith(nfc(DD) + os.sep):      # duplicate of a story/page elsewhere
                    newo = os.path.relpath(q, tdir(tgt))                             # in data.done: row -> UNROUTED
                else:
                    problems.append(('summary output not resolved', root, o))
            stem = key(os.path.splitext(r['page'])[0])
            owner_target.setdefault((root, stem), tgt)
            nr = dict(r)
            nr['page'] = f"{root}/{r['page']}"
            nr['output'] = newo
            add_summary.setdefault(tgt, []).append(nr)
        rows = list(csv.DictReader(open(os.path.join(R, f'{root}_images_manifest.csv'), encoding='utf-8-sig', newline='')))
        if rows:
            headers.setdefault('manifest', list(rows[0].keys()))
        for r in rows:
            sf = r['source_file']
            pg = sf.split('_files/')[0] if '_files/' in sf else os.path.splitext(sf)[0]
            tgt = owner_target.get((root, key(pg)), UNROUTED)
            o = r['output']
            newo = ''
            if o:
                q = nfc(os.path.join(R, o))
                if (q, tdir(tgt)) in img_new:
                    newo = os.path.relpath(img_new[(q, tdir(tgt))], tdir(tgt))
                else:
                    hits = [v for (s, T), v in img_new.items() if s == q]
                    if hits:
                        newo = os.path.relpath(hits[0], tdir(tgt))
                    elif os.path.isfile(q) and q.startswith(nfc(DL) + os.sep):        # flat images / library / images-only
                        newo = os.path.relpath(q, tdir(tgt))
                    else:
                        problems.append(('manifest output not resolved', root, o))
            nr = dict(r)
            nr['source_file'] = f'{root}/{sf}'
            nr['output'] = newo
            add_manifest.setdefault(tgt, []).append(nr)

    # ---------- report
    print('pages', len(page_new), '| images to copy', len(copies), '| txt stories', sum(len(v) for v in txt_plan.values()))
    for t in sorted(set(add_summary) | set(add_manifest)):
        n_pages = sum(1 for v in page_new.values() if v[0] == t)
        print(f'   {t:32} pages {n_pages:4}  summary rows {len(add_summary.get(t, [])):4}  manifest rows {len(add_manifest.get(t, [])):5}'
              f"{'  (new root)' if not os.path.isdir(tdir(t)) else ''}")
    for topic, items in txt_plan.items():
        print(f'   txt {os.path.relpath(txt_file(topic), TXT)}: +{len(items)}'
              + ('' if os.path.exists(txt_file(topic)) else ' (new file)'))
    for x in problems[:20]:
        print('   PROBLEM', x)
    if problems:
        sys.exit(f'{len(problems)} problems; nothing written')
    if not go:
        print('dry run; add --go')
        return

    # ---------- act
    os.makedirs(backup, exist_ok=False)
    touched_csv = set()
    for t in set(add_summary) | set(add_manifest):
        T = tdir(t)
        for kind in ('summary', 'images_manifest'):
            touched_csv.add(os.path.join(T, f'{tname(t)}_{kind}.csv'))
    for p in sorted(touched_csv) + [txt_file(t) for t in txt_plan] + \
            [txt_file(t)[:-4] + '.manifest.csv' for t in txt_plan] + [os.path.join(TXT, 'routing_report.csv')]:
        if os.path.exists(p):
            dst = os.path.join(backup, os.path.relpath(p, DD))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(p, dst)
    for t in set(add_summary) | set(add_manifest):
        T = tdir(t)
        if not os.path.isdir(T):
            os.makedirs(os.path.join(T, 'reports'))
            os.makedirs(os.path.join(T, 'images', tname(t)))
            for kind, hk in (('summary', 'summary'), ('images_manifest', 'manifest')):
                with open(os.path.join(T, f'{tname(t)}_{kind}.csv'), 'w', encoding='utf-8-sig', newline='') as fh:
                    csv.writer(fh, lineterminator='\r\n').writerow(headers[hk] + (['note'] if 'note' not in headers[hk] else []))
    for s, d in copies:
        os.makedirs(os.path.dirname(d), exist_ok=True)
        assert not os.path.exists(d), d          # never overwrite (APFS is case-insensitive)
        shutil.copy2(s, d)
    for d, text in writes:
        assert not os.path.exists(d), d
        open(d, 'w', encoding='utf-8').write(text)
    for t in set(add_summary) | set(add_manifest):
        T = tdir(t)
        for kind, rowsets in (('summary', add_summary), ('images_manifest', add_manifest)):
            p = os.path.join(T, f'{tname(t)}_{kind}.csv')
            rows, dump = load_csv(p)
            h = rows[0]
            for r in rowsets.get(t, []):
                rows.append([r.get(c, '') for c in h])
                extra = set(r) - set(h)
                assert not extra, (p, extra)
            open(p, 'wb').write(dump(rows))
    # txt appends
    for topic, items in txt_plan.items():
        tf = txt_file(topic)
        mf = tf[:-4] + '.manifest.csv'
        series = is_series(topic)
        old = open(tf, encoding='utf-8-sig').read().rstrip('\n') if os.path.exists(tf) else ''
        if not os.path.exists(mf):
            assert not old, ('txt without manifest', tf)
            with open(mf, 'w', encoding='utf-8-sig', newline='') as fh:
                csv.writer(fh, lineterminator='\n').writerow(SERIES_HEADER if series else LOC_HEADER)
        mrows, mdump = load_csv(mf)
        assert mrows[0] == (SERIES_HEADER if series else LOC_HEADER), ('unexpected manifest header', mf, mrows[0])
        no = int(mrows[-1][0]) if len(mrows) > 1 else 0
        for root, fname, text, basis, top in items:
            start = old.count('\n') + 3 if old else 1
            old = (old + '\n\n' + text) if old else text
            end = start + text.count('\n')
            no += 1
            if series:
                mrows.append([str(no), re.sub(r'\.txt$', '', fname), f'{root}／{fname}', '', '', str(start), str(end), str(len(text))])
            else:
                mrows.append([str(no), fname, str(start), str(end), str(len(text))])
        open(tf, 'w', encoding='utf-8', newline='\n').write(old + '\n')
        open(mf, 'wb').write(mdump(mrows))
    rr = os.path.join(TXT, 'routing_report.csv')
    rrows, rdump = load_csv(rr)
    no = int(rrows[-1][0]) if len(rrows) > 1 else 0
    for topic, items in txt_plan.items():
        for root, fname, text, basis, top in items:
            no += 1
            rrows.append([str(no), f'{root}／{fname}', topic, basis, top])
    open(rr, 'wb').write(rdump(rrows))
    print('written; backups in', backup)


if __name__ == '__main__':
    main()
