"""Reads the specification and keeps the account of what was read.

The document is cut into clauses, and each clause into units (a sentence, a table row, a list item, a figure).
Every unit must end up quoted by a requirement or set aside with a reason, so nothing is forgotten in silence.
.docx is read directly, automatic numbering included. .pdf needs pdftotext. .md and .txt are read as they are."""
import difflib
import hashlib
import json
import os
import re
import shutil
import xml.etree.ElementTree as ET
import zipfile

from .cfg import Stop
from .farm import sh

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
TAG = r"\b(?:REQ|RQ|HWR|SWR|SRS|ERS|MRS|SDS|DDS|SPEC)[-_][A-Z0-9_\-]*\d+\b"


def norm(s):
    """Quotes are compared without spacing, dashes and quote marks: those change from one tool to the next."""
    s = s.replace("\u00a0", " ").replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"[\u2010-\u2015\u2212]", "-", s)
    return re.sub(r"\s+", " ", s.replace("`", "").replace("*", "")).strip()


def sentences(text):
    """Cuts a paragraph. A dot inside 0.5, e.g. or v1.2 does not end a sentence."""
    text = re.sub(r"\s+", " ", text).strip()
    out, start = [], 0
    for m in re.finditer(r"[.!?;](?=\s+[\"'(`]?[A-Z0-9`\u00c0-\u00dc])", text):
        head = text[start:m.end()]
        if re.search(r"(?:\b(?:e\.g|i\.e|etc|cf|fig|sec|no|vs|approx|resp|max|min|typ)|\b[A-Z])\.$", head, re.I):
            continue
        out.append(head.strip())
        start = m.end()
    if text[start:].strip():
        out.append(text[start:].strip())
    return out


class Doc(object):
    """Collects clauses in order."""

    def __init__(self, name):
        self.name, self.clauses, self.count = name, [], [0] * 9
        self.now = None

    def heading(self, level, title, number=None):
        level = max(1, min(9, level))
        m = re.match(r"^((?:\d+|[A-Z])(?:\.\d+)*)\.?\s+(.*)$", title)
        if number is None and m and (m.group(1)[0].isdigit() or "." in m.group(1)):
            number, title = m.group(1), m.group(2)
        if number is None:
            self.count[level - 1] += 1
            for i in range(level, 9):
                self.count[i] = 0
            number = ".".join(str(c or 1) for c in self.count[:level])
        else:
            parts = [int(p) if p.isdigit() else 1 for p in number.split(".")]
            for i in range(9):
                self.count[i] = parts[i] if i < len(parts) else 0
        self.now = {"clause": number, "title": norm(title), "units": []}
        self.clauses.append(self.now)

    def unit(self, kind, text, **more):
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            return
        if self.now is None:
            self.heading(1, "Front matter", "0")
        u = {"kind": kind, "text": text}
        u.update(more)
        self.now["units"].append(u)

    def paragraph(self, text, kind="text"):
        for s in sentences(text):
            self.unit(kind, s)

    def done(self):
        seen = {}
        for c in self.clauses:
            n = seen[c["clause"]] = seen.get(c["clause"], 0) + 1
            if n > 1:
                c["clause"] += "~%d" % n                         # two clauses with the same number: keep both
            for i, u in enumerate(c["units"], 1):
                u["id"] = "%s/%d" % (c["clause"], i)
                tags = re.findall(TAG, u["text"])
                if tags:
                    u["tag"] = tags[0]
            c["hash"] = hashlib.sha1(norm(" ".join(u["text"] for u in c["units"])).encode()).hexdigest()[:10]
        return [c for c in self.clauses if c["units"] or c["title"]]


# ---------------------------------------------------------------- Word

class Numbering(object):
    """Rebuilds the numbers Word computes when it displays the document."""

    def __init__(self, z):
        self.levels, self.of, self.over, self.count = {}, {}, {}, {}
        if "word/numbering.xml" not in z.namelist():
            return
        root = ET.fromstring(z.read("word/numbering.xml"))
        links = {}
        for a in root.findall(W + "abstractNum"):
            i, lv = a.get(W + "abstractNumId"), {}
            for l in a.findall(W + "lvl"):
                def val(tag, default):
                    e = l.find(W + tag)
                    return e.get(W + "val") if e is not None else default
                lv[int(l.get(W + "ilvl"))] = {"start": int(val("start", "1")), "fmt": val("numFmt", "decimal"),
                                              "text": val("lvlText", ""), "style": val("pStyle", None)}
            self.levels[i] = lv
            s = a.find(W + "numStyleLink")
            if s is not None:
                links[i] = s.get(W + "val")
            s = a.find(W + "styleLink")
            if s is not None:
                links["=" + s.get(W + "val")] = i
        for a, style in list(links.items()):
            if not a.startswith("=") and "=" + style in links:
                self.levels[a] = self.levels[links["=" + style]]
        for n in root.findall(W + "num"):
            i = n.get(W + "numId")
            self.of[i] = n.find(W + "abstractNumId").get(W + "val")
            for o in n.findall(W + "lvlOverride"):
                s = o.find(W + "startOverride")
                if s is not None:
                    self.over[(i, int(o.get(W + "ilvl")))] = int(s.get(W + "val"))

    @staticmethod
    def show(n, fmt):
        if fmt in ("lowerLetter", "upperLetter"):
            s = chr(97 + (n - 1) % 26) * ((n - 1) // 26 + 1)
            return s if fmt == "lowerLetter" else s.upper()
        if fmt in ("lowerRoman", "upperRoman"):
            out = ""
            for v, t in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"),
                         (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
                while n >= v:
                    out, n = out + t, n - v
            return out if fmt == "lowerRoman" else out.upper()
        return "" if fmt in ("bullet", "none") else str(n)

    def next(self, num, lvl):
        """The label of the next paragraph of this list, '' for a bullet."""
        a = self.of.get(num)
        lv = self.levels.get(a, {})
        if lvl not in lv:
            return ""
        c = self.count.setdefault(a, {})
        if (num, lvl) in self.over:                              # a restart applies once
            c[lvl] = self.over.pop((num, lvl)) - 1
        c[lvl] = c.get(lvl, lv[lvl]["start"] - 1) + 1
        for deeper in [k for k in c if k > lvl]:
            del c[deeper]
        for k in range(lvl):
            c.setdefault(k, lv.get(k, {"start": 1})["start"])

        def one(m):
            k = int(m.group(1)) - 1
            fmt = lv.get(k, {}).get("fmt", "decimal")
            return self.show(c.get(k, 1), "decimal" if lv[lvl].get("legal") else fmt)
        return re.sub(r"%(\d)", one, lv[lvl]["text"]).strip() if lv[lvl]["fmt"] != "bullet" else ""


def read_docx(path, images):
    z = zipfile.ZipFile(path)
    body = ET.fromstring(z.read("word/document.xml")).find(W + "body")
    rels, styles = {}, {}
    if "word/_rels/document.xml.rels" in z.namelist():
        for r in ET.fromstring(z.read("word/_rels/document.xml.rels")):
            rels[r.get("Id")] = r.get("Target")
    if "word/styles.xml" in z.namelist():
        for s in ET.fromstring(z.read("word/styles.xml")).findall(W + "style"):
            d = {"name": "", "based": None, "outline": None, "num": None, "lvl": None}
            for tag, key in (("name", "name"), ("basedOn", "based")):
                e = s.find(W + tag)
                if e is not None:
                    d[key] = e.get(W + "val")
            p = s.find(W + "pPr")
            if p is not None:
                _props(p, d)
            styles[s.get(W + "styleId")] = d
    numbering, doc = Numbering(z), Doc(os.path.basename(path))

    def style(sid, key):
        for _ in range(12):
            if sid not in styles:
                return None
            if styles[sid][key] is not None:
                return styles[sid][key]
            sid = styles[sid]["based"]
        return None

    def text(e):
        out = []
        for x in e.iter():
            if x.tag == W + "t":
                out.append(x.text or "")
            elif x.tag in (W + "tab", W + "br", W + "cr"):
                out.append(" ")
            elif x.tag == W + "noBreakHyphen":
                out.append("-")
        return "".join(out)

    def figures(e):
        for x in e.iter():
            rid = x.get(R + "embed") or (x.get(R + "id") if x.tag.endswith("}imagedata") else None)
            if rid and rid in rels and "media/" in rels[rid]:
                src = "word/" + rels[rid].lstrip("/").replace("word/", "")
                if src in z.namelist():
                    os.makedirs(images, exist_ok=True)
                    out = os.path.join(images, "%s_%s" % (re.sub(r"\W+", "_", doc.name), os.path.basename(src)))
                    with open(out, "wb") as f:
                        f.write(z.read(src))
                    out = to_png(out)
                    doc.unit("figure", "Figure in clause %s: %s" % (doc.now["clause"] if doc.now else "0",
                                                                     os.path.basename(out)), file=out)

    def paragraph(p):
        d = {"outline": None, "num": None, "lvl": None}
        props, sid = p.find(W + "pPr"), None
        if props is not None:
            s = props.find(W + "pStyle")
            sid = s.get(W + "val") if s is not None else None
            _props(props, d)
        t = text(p).strip()
        num = d["num"] if d["num"] is not None else style(sid, "num")
        lvl = d["lvl"] if d["lvl"] is not None else style(sid, "lvl")
        out = d["outline"] if d["outline"] is not None else style(sid, "outline")
        name = (styles.get(sid, {}).get("name") or "").lower()
        m = re.match(r"^(?:heading|titre|\u00fcberschrift) (\d)$", name)
        if m:
            out = int(m.group(1)) - 1
        if name.startswith("toc") or name.startswith("table of"):
            return
        label = ""
        if num and num != "0" and t:
            label = numbering.next(num, int(lvl or 0))
        if t and out is not None and out < 9:
            n = re.sub(r"[^\w.]", "", label).strip(".") if label else None
            doc.heading(out + 1, t, n if n and re.match(r"^[\dA-Z]+(\.\d+)*$", n) else None)
        elif t:
            kind = "item" if num and num != "0" else "text"
            if name == "caption" or name.startswith("l\u00e9gende"):
                doc.unit("caption", t)
            elif label and not re.match(r"^[\W]*$", label):
                parts = sentences(t)
                doc.unit(kind, "%s %s" % (label, parts[0]))
                for s in parts[1:]:
                    doc.unit(kind, s)
            else:
                doc.paragraph(t, kind)
        figures(p)

    def table(t):
        head = None
        for row in t.findall(W + "tr"):
            cells = [re.sub(r"\s+", " ", " ".join(text(p) for p in c.iter(W + "p"))).strip() for c in row.findall(W + "tc")]
            if head is None:
                head = cells
                doc.unit("table", " | ".join(cells))
            else:
                doc.unit("row", " | ".join(cells), columns=head)
            for c in row.findall(W + "tc"):
                figures(c)

    def walk(parent):
        for e in parent:
            if e.tag == W + "p":
                paragraph(e)
            elif e.tag == W + "tbl":
                table(e)
            elif e.tag in (W + "sdt", W + "ins", W + "customXml"):
                inner = e.find(W + "sdtContent")
                if inner is not None and "Table of Contents" in ET.tostring(e, encoding="unicode")[:3000]:
                    continue
                walk(inner if inner is not None else e)
    walk(body)
    return doc.done()


def _props(p, d):
    e = p.find(W + "outlineLvl")
    if e is not None:
        d["outline"] = int(e.get(W + "val"))
    n = p.find(W + "numPr")
    if n is not None:
        i, l = n.find(W + "numId"), n.find(W + "ilvl")
        if i is not None:
            d["num"] = i.get(W + "val")
        if l is not None:
            d["lvl"] = l.get(W + "val")
        elif d["lvl"] is None and d["outline"] is not None:
            d["lvl"] = d["outline"]


def to_png(path):
    """Word drawings are often EMF or WMF: convert them if LibreOffice is there, so that an agent can look."""
    if path.lower().endswith((".png", ".jpg", ".jpeg", ".gif")):
        return path
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if exe:
        sh([exe, "--headless", "--convert-to", "png", "--outdir", os.path.dirname(path), path], 120)
        png = os.path.splitext(path)[0] + ".png"
        if os.path.exists(png):
            return png
    return path


# ---------------------------------------------------------------- PDF, Markdown, text

def read_pdf(path, images):
    if not shutil.which("pdftotext"):
        raise Stop("pdftotext is not installed here. Export %s to .docx or .md, or install poppler" % path)
    code, out = sh(["pdftotext", "-layout", "-enc", "UTF-8", path, "-"], 300)
    if code:
        raise Stop("pdftotext failed on %s: %s" % (path, out[:300]))
    pages = out.split("\f")
    if len(re.sub(r"\s", "", out)) < 40 * max(1, len(pages)):
        raise Stop("%s holds almost no text: it is a scan. It needs OCR first" % path)
    count = {}
    for p in pages:
        for l in set(re.sub(r"\d+", "#", x.strip()) for x in p.splitlines() if x.strip()):
            count[l] = count.get(l, 0) + 1
    doc, para = Doc(os.path.basename(path)), []

    def flush():
        if para:
            doc.paragraph(" ".join(para))
            del para[:]
    for p in pages:
        for l in p.splitlines():
            s = l.strip()
            if not s:
                flush()
                continue
            if len(pages) > 3 and count[re.sub(r"\d+", "#", s)] > len(pages) / 2:
                continue                                         # page header or footer
            if re.search(r"\.{4,}\s*\d+$|(?:\. ){4,}\d*$", s):
                continue                                         # table of contents
            m = re.match(r"^(\d+(?:\.\d+)*)\.?\s{1,8}([A-Z\u00c0-\u00dc][^.;]{2,90})$", s)
            if m and (len(m.group(1)) > 1 or len(s) < 60) and not re.search(r"\s{3,}\S+\s{3,}", s):
                flush()
                doc.heading(m.group(1).count(".") + 1, m.group(2), m.group(1))
            elif re.search(r"\S\s{3,}\S+.*\s{3,}\S", l):
                flush()
                doc.unit("row", re.sub(r"\s{2,}", " | ", s))
            elif re.match(r"^[\u2022\u25cf\u25aa\-\u2013*]\s+", s):
                flush()
                para.append(re.sub(r"^\S\s+", "", s))
            else:
                para.append(s)
        flush()
    if shutil.which("pdftoppm"):
        for n, p in enumerate(pages, 1):
            if re.search(r"(?mi)^\s*(figure|fig\.)\s*\d", p):
                os.makedirs(images, exist_ok=True)
                base = os.path.join(images, "%s_p%d" % (re.sub(r"\W+", "_", doc.name), n))
                sh(["pdftoppm", "-r", "110", "-png", "-singlefile", "-f", str(n), "-l", str(n), path, base], 60)
                if os.path.exists(base + ".png"):
                    doc.unit("figure", "Page %d holds a figure: %s" % (n, os.path.basename(base + ".png")), file=base + ".png")
    return doc.done()


def read_md(path, images):
    doc, para, head = Doc(os.path.basename(path)), [], None

    def flush():
        if para:
            doc.paragraph(" ".join(para))
            del para[:]
    for l in open(path, encoding="utf-8", errors="replace"):
        l = l.rstrip()
        m = re.match(r"^(#{1,6})\s+(.*)$", l)
        if m:
            flush()
            head = None
            number = re.match(r"^\d", m.group(2))
            if len(m.group(1)) == 1 and not number and not doc.clauses:
                continue                                         # the title of the document
            doc.heading(len(m.group(1)) - (0 if number else 1) or 1, m.group(2))
        elif l.lstrip().startswith("|"):
            flush()
            cells = [c.strip() for c in l.strip().strip("|").split("|")]
            if all(re.match(r"^:?-+:?$", c) for c in cells):
                continue
            if head is None:
                head = cells
                doc.unit("table", " | ".join(cells))
            else:
                doc.unit("row", " | ".join(cells), columns=head)
        elif re.match(r"^\s*(?:[-*+]|\d+[.)])\s+", l):
            flush()
            head = None
            para.append(re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", l))
        elif re.match(r"^!\[", l.strip()):
            flush()
            m = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)", l.strip())
            f = os.path.join(os.path.dirname(path), m.group(2)) if m else ""
            doc.unit("figure", "Figure: %s" % (m.group(1) if m else l), file=f)
        elif not l.strip():
            flush()
            head = None
        elif l.startswith("  ") and para:
            para.append(l.strip())
        else:
            # one sentence per line is a common way to write a spec: each line is a unit of its own
            if para and re.search(r"[.!?]$", para[-1]):
                flush()
            para.append(l.strip())
    flush()
    return doc.done()


READ = {".docx": read_docx, ".docm": read_docx, ".pdf": read_pdf, ".md": read_md, ".txt": read_md, ".markdown": read_md}


class Spec(object):
    """The imported documents, under argos_data/spec/."""

    def __init__(self, cfg):
        self.dir = os.path.join(cfg.ledger, "spec")
        self.cfg, self.docs = cfg, {}
        if os.path.isdir(self.dir):
            for f in sorted(os.listdir(self.dir)):
                if f.endswith(".json"):
                    d = json.load(open(os.path.join(self.dir, f)))
                    self.docs[d["doc"]] = d

    def sources(self):
        return sorted(set(self.cfg.spec_files()) | {os.path.normpath(os.path.join(self.cfg.root, d["source"]))
                                                    for d in self.docs.values()})

    def outdated(self):
        """Local edits need a new import even when the Git or SVN revision is unchanged."""
        imported = {os.path.normpath(os.path.join(self.cfg.root, d["source"])): d for d in self.docs.values()}
        changed = []
        for path in self.sources():
            doc = imported.get(path, {})
            try:
                with open(path, "rb") as f:
                    data = f.read()
                if "sha256" in doc:
                    current = hashlib.sha256(data).hexdigest() == doc["sha256"]
                else:                                           # older imports sometimes recorded a content hash
                    current = doc.get("revision") == "sha1 " + hashlib.sha1(data).hexdigest()[:10]
            except OSError:
                current = False
            if not current:
                changed.append(os.path.relpath(path, self.cfg.root))
        return changed

    def load(self, path, name=None):
        """Imports a document. Returns (document, clauses that changed since the last import, clauses that are gone).
        A clause that only got another number is not a change: self.moved maps its old number to the new one."""
        ext = os.path.splitext(path)[1].lower()
        if ext == ".doc":
            raise Stop("%s is an old .doc file: save it as .docx" % path)
        if ext not in READ:
            raise Stop("cannot read %s. Known: %s" % (path, " ".join(sorted(READ))))
        given, name = name, name or os.path.splitext(os.path.basename(path))[0]
        with open(path, "rb") as f:
            checksum = hashlib.sha256(f.read()).hexdigest()
        clauses = READ[ext](path, os.path.join(self.dir, "img"))
        for clause in clauses:
            for unit in clause["units"]:
                if unit.get("file"):
                    unit["file"] = os.path.relpath(unit["file"], self.cfg.root)
        if name not in self.docs and not given:                  # my_ip_v2.docx after my_ip_v1.docx?
            text = set(norm(u["text"]) for c in clauses for u in c["units"])
            for n, d in self.docs.items():
                had = set(norm(u["text"]) for c in d["clauses"] for u in c["units"])
                if text and had and len(text & had) >= 0.4 * min(len(text), len(had)):
                    raise Stop("%s looks like another version of %s. If it is:  argos spec import %s --as %s\n"
                               "If it really is another document:           argos spec import %s --as %s" % (name, n, path, n, path, name))
        before = self.docs.get(name, {}).get("clauses", [])
        old = dict((c["clause"], c["hash"]) for c in before)
        new = dict((c["clause"], c["hash"]) for c in clauses)
        empty = hashlib.sha1(b"").hexdigest()[:10]
        self.moved = {}
        for o, h in old.items():
            to = [n for n, x in new.items() if x == h and old.get(n) != h]
            if new.get(o) != h and h != empty and len(to) == 1 and list(old.values()).count(h) == 1:
                self.moved[o] = to[0]
        changed = [c["clause"] for c in clauses if old and old.get(c["clause"]) != c["hash"] and c["clause"] not in self.moved.values()
                   and (c["units"] or c["clause"] in old)]
        if before and old != new:                                # the previous version, for 'argos spec diff'
            keep = os.path.join(self.dir, "previous")
            os.makedirs(keep, exist_ok=True)
            with open(os.path.join(keep, name + ".json"), "w") as f:
                json.dump(dict(self.docs[name], moved=self.moved), f, indent=1, ensure_ascii=False)
        d = {"doc": name, "source": os.path.relpath(path, self.cfg.root), "clauses": clauses,
             "revision": self._revision(path), "sha256": checksum}
        os.makedirs(self.dir, exist_ok=True)
        with open(os.path.join(self.dir, name + ".json"), "w") as f:
            json.dump(d, f, indent=1, ensure_ascii=False)
            f.write("\n")
        self.docs[name] = d
        return d, changed, [c for c in old if c not in new and c not in self.moved]

    def previous(self, name):
        p = os.path.join(self.dir, "previous", name + ".json")
        return json.load(open(p)) if os.path.exists(p) else None

    def diff(self, name):
        """[(clause, text of the previous version or None, new text or None)], sentence by sentence."""
        a = self.previous(name)
        if not a:
            return []
        moved, out = a.get("moved", {}), []
        was = dict((moved.get(c["clause"], c["clause"]), c) for c in a["clauses"])
        now = dict((c["clause"], c) for c in self.docs[name]["clauses"])
        for n in list(now) + [n for n in was if n not in now]:
            x, y = ([norm(u["text"]) for u in d.get(n, {"units": []})["units"]] for d in (was, now))
            for op, i, j, k, l in difflib.SequenceMatcher(None, x, y, False).get_opcodes():
                if op != "equal":
                    p, q = x[i:j], y[k:l]
                    out += [(n, p[z] if z < len(p) else None, q[z] if z < len(q) else None) for z in range(max(len(p), len(q)))]
        return out

    @staticmethod
    def _revision(path):
        for cmd in (["svn", "info", "--show-item", "last-changed-revision", path],
                    ["git", "-C", os.path.dirname(os.path.abspath(path)), "log", "-1", "--format=%h", "--", path]):
            if shutil.which(cmd[0]):
                code, out = sh(cmd, 30)
                if code == 0 and out.strip():
                    return "%s %s" % (cmd[0], out.strip().splitlines()[0])
        return "sha1 " + hashlib.sha1(open(path, "rb").read()).hexdigest()[:10]

    def clause(self, number, doc=None):
        hits = [(n, c) for n, d in self.docs.items() for c in d["clauses"]
                if c["clause"] == str(number) and (doc is None or n == doc)]
        if not hits:
            raise Stop("clause %s does not exist%s" % (number, " in " + doc if doc else ""))
        if len(hits) > 1:
            raise Stop("clause %s exists in several documents (%s): give \"doc\"" % (number, ", ".join(n for n, _ in hits)))
        return hits[0]

    def units(self):
        for n, d in sorted(self.docs.items()):
            for c in d["clauses"]:
                for u in c["units"]:
                    yield n, c, u
