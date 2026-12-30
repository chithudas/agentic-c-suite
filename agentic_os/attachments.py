"""Ideas can arrive as files: documents (text, Markdown, PDF, Word, PowerPoint, Excel), pictures, and zip files
of any of these.

Text is pulled out of documents. Pictures, uploaded on their own or found inside a PDF, Word or PowerPoint
file, are described once by a model that can see, and the description is cached beside the picture so a
resumed run doesn't pay for it again. Everything is folded into one Markdown brief the whole team can read:
most providers' models can't see images, so a written description is what every agent can use."""
import base64
import hashlib
import html
import io
import re
import zipfile
from pathlib import Path

IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
               ".webp": "image/webp"}
TEXT_TYPES = {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".yaml", ".yml", ".html", ".htm", ".xml"}
DOC_TYPES = {".pdf", ".docx", ".pptx", ".xlsx", ".xlsm"}
ARCHIVE_TYPES = {".zip"}
ACCEPT = sorted(set(IMAGE_TYPES) | TEXT_TYPES | DOC_TYPES | ARCHIVE_TYPES)
MAX_FILE = 20 * 2**20        # bytes per uploaded file
MAX_TOTAL = 40 * 2**20       # bytes per run
MAX_CHARS = 60_000           # text kept from one document; the rest is cut with a note
MAX_PICTURES = 15            # pictures described per run (uploaded plus found in documents)
MIN_SIDE = 80                # smaller embedded images are icons, bullets and logos: skipped
MAX_SIDE = 1568              # longer side sent to the vision model; larger costs more and sees no more
MAX_MEMBERS = 50             # files read from one zip; the rest are listed as skipped
MAX_CELLS = 20_000           # cells read from one workbook; enough for a requirements sheet

DESCRIBE_PROMPT = (
    "This picture is part of a product brief a team of specialists will build from. None of them can see it, "
    "so describe it for them in full: what it shows, every piece of text in it (quoted exactly), layout and "
    "UI elements, diagrams with their boxes and arrows, data in charts and tables, colours and style where "
    "they matter. Be concrete and complete; don't guess at intent beyond what is shown.")


def safe_name(name):
    """A file name that can't climb out of a folder or surprise a shell."""
    name = re.sub(r"[^\w.\- ]+", "_", Path(name or "file").name).strip(" .") or "file"
    return name[:120]


def kind(name):
    ext = Path(name).suffix.lower()
    return ("image" if ext in IMAGE_TYPES else "text" if ext in TEXT_TYPES else "doc" if ext in DOC_TYPES else
            "archive" if ext in ARCHIVE_TYPES else None)


def _xml_text(xml, para_tag):
    """Plain text from Office XML: one line per paragraph, tags dropped."""
    out = []
    for p in re.split(rf"</{para_tag}>", xml):
        p = re.sub(r"<w:tab/>|<a:tab/>", "\t", p)
        p = re.sub(r"<w:br/>|<a:br/>", "\n", p)
        t = html.unescape(re.sub(r"<[^>]+>", "", p)).strip()
        if t:
            out.append(t)
    return "\n".join(out)


def _office(data, ext):
    """Text and pictures from a .docx or .pptx (both are zip files of XML and media)."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        if ext == ".docx":
            text = _xml_text(z.read("word/document.xml").decode("utf-8", "replace"), "w:p")
        else:
            num = lambda n: int(re.search(r"(\d+)", Path(n).name).group(1))
            slides = sorted((n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=num)
            text = "\n\n".join(f"[Slide {num(n)}]\n" + _xml_text(z.read(n).decode("utf-8", "replace"), "a:p")
                               for n in slides)
        media = [(Path(n).name, z.read(n)) for n in names
                 if n.startswith(("word/media/", "ppt/media/")) and Path(n).suffix.lower() in IMAGE_TYPES]
    return text, media


def _col(ref):
    """Column number (0 for A) of a cell reference such as C7."""
    n = 0
    for ch in re.match(r"[A-Z]*", ref).group():
        n = n * 26 + ord(ch) - 64
    return max(n - 1, 0)


def _xlsx(data):
    """Text from an Excel workbook: each sheet as tab-separated rows, under its name. Values as last saved:
    formulas give their result, dates show as Excel's day numbers."""
    unesc = lambda t: html.unescape(re.sub(r"<[^>]+>", "", t))
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = set(z.namelist())
        read = lambda n: z.read(n).decode("utf-8", "replace") if n in names else ""
        shared = [unesc("".join(re.findall(r"<t[^>]*>(.*?)</t>", si, re.S)))
                  for si in re.findall(r"<si>(.*?)</si>", read("xl/sharedStrings.xml"), re.S)]
        targets = dict(re.findall(r'<Relationship[^>]*Id="([^"]+)"[^>]*Target="([^"]+)"', read("xl/_rels/workbook.xml.rels")))
        targets |= {k: v for v, k in re.findall(r'<Relationship[^>]*Target="([^"]+)"[^>]*Id="([^"]+)"',
                                                read("xl/_rels/workbook.xml.rels"))}
        sheets, cells = [], 0
        for tag in re.findall(r"<sheet\b[^>]*>", read("xl/workbook.xml")):
            name = html.unescape((re.search(r'name="([^"]*)"', tag) or [0, "Sheet"])[1])
            rid = (re.search(r'r:id="([^"]+)"', tag) or [0, ""])[1]
            target = targets.get(rid, "").lstrip("/")
            target = target if target.startswith("xl/") else "xl/" + target
            rows = []
            for row in re.findall(r"<row\b[^>]*>(.*?)</row>", read(target), re.S):
                vals = []
                for attrs, body in re.findall(r"<c\b([^>]*?)(?:/>|>(.*?)</c>)", row, re.S):
                    if cells >= MAX_CELLS:
                        break
                    ref = (re.search(r'r="([A-Z]+)', attrs) or [0, ""])[1]
                    t = (re.search(r'\bt="([^"]+)"', attrs) or [0, ""])[1]
                    v = re.search(r"<v>(.*?)</v>", body or "", re.S)
                    if t == "s" and v:
                        val = shared[int(v[1])] if v[1].isdigit() and int(v[1]) < len(shared) else ""
                    elif t == "inlineStr":
                        val = unesc("".join(re.findall(r"<t[^>]*>(.*?)</t>", body or "", re.S)))
                    elif t == "b" and v:
                        val = "TRUE" if v[1] == "1" else "FALSE"
                    else:
                        val = unesc(v[1]) if v else ""
                    if val == "":
                        continue
                    cells += 1
                    col = _col(ref) if ref else len(vals)
                    vals += [""] * (col - len(vals))
                    vals[col:col + 1] = [val.replace("\t", " ").replace("\n", " ")]
                if vals:
                    rows.append("\t".join(vals))
            sheets.append(f"[Sheet: {name}]\n" + ("\n".join(rows) or "(empty)"))
        if cells >= MAX_CELLS:
            sheets.append(f"[… cut: only the first {MAX_CELLS:,} cells were read]")
    return "\n\n".join(sheets), []


def _pdf(data):
    from pypdf import PdfReader  # pip install pypdf
    reader, pages, media = PdfReader(io.BytesIO(data)), [], []
    for i, page in enumerate(reader.pages, 1):
        pages.append(f"[Page {i}]\n{(page.extract_text() or '').strip()}")
        try:
            for img in page.images:
                buf = io.BytesIO()
                img.image.save(buf, "PNG")
                media.append((f"page{i}-{safe_name(img.name)}.png", buf.getvalue()))
        except Exception:  # an image pypdf can't decode: the page text still counts
            pass
    return "\n\n".join(pages), media


def extract(path, data=None):
    """(text or None, [(picture name, bytes)]) for one uploaded file (or `data` under that name)."""
    path = Path(path)
    ext, data = path.suffix.lower(), path.read_bytes() if data is None else data
    if ext in IMAGE_TYPES:
        return None, [(path.name, data)]
    if ext in TEXT_TYPES:
        return data.decode("utf-8", "replace"), []
    if ext == ".pdf":
        return _pdf(data)
    if ext in (".docx", ".pptx"):
        return _office(data, ext)
    if ext in (".xlsx", ".xlsm"):
        return _xlsx(data)
    raise ValueError(f"{path.name}: unsupported file type" + (": save it as .xlsx" if ext == ".xls" else ""))


def unpack(path):
    """([(label, name, bytes)], note) for one upload. A zip gives the files inside it that can be read, read in
    memory and never written out (no zips inside zips), and a note listing what was left out; any other file
    gives itself, read from disk."""
    path = Path(path)
    if path.suffix.lower() not in ARCHIVE_TYPES:
        return [(path.name, path.name, path.read_bytes())], None
    out, skipped, total = [], [], 0
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            parts = Path(info.filename).parts
            if info.is_dir() or "__MACOSX" in parts or any(p.startswith(".") for p in parts):
                continue
            name = "/".join(safe_name(p) for p in parts)
            label = f"{path.name} › {name}"
            why = ("not a file type that can be read" if kind(name) in (None, "archive") else
                   "password protected" if info.flag_bits & 1 else
                   f"more than {MAX_MEMBERS} files" if len(out) >= MAX_MEMBERS else
                   f"larger than {MAX_FILE >> 20} MB" if info.file_size > MAX_FILE else
                   f"over {MAX_TOTAL >> 20} MB unpacked in all" if total + info.file_size > MAX_TOTAL else None)
            if not why:
                with z.open(info) as fh:
                    data = fh.read(MAX_FILE + 1)  # the size a zip claims can lie: never read past the limit
                why = (f"larger than {MAX_FILE >> 20} MB" if len(data) > MAX_FILE else
                       f"over {MAX_TOTAL >> 20} MB unpacked in all" if total + len(data) > MAX_TOTAL else None)
            if why:
                skipped.append(f"- {name}: {why}")
                continue
            total += len(data)
            out.append((label, name, data))
    note = ("Not read from this zip:\n" + "\n".join(skipped)) if skipped else None
    return out, note if out else (note or "(no files in this zip can be read)")


def prepare_image(data):
    """(media type, bytes) small enough to send, or None for an icon-sized picture. Needs Pillow to shrink;
    without it, pictures go as they are."""
    try:
        from PIL import Image
    except ImportError:
        return "image/png", data
    im = Image.open(io.BytesIO(data))
    if min(im.size) < MIN_SIDE:
        return None
    im.thumbnail((MAX_SIDE, MAX_SIDE))
    if im.mode not in ("RGB", "L"):
        bg = Image.new("RGB", im.size, "white")
        im = im.convert("RGBA")
        bg.paste(im, mask=im.split()[-1])
        im = bg
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return "image/jpeg", buf.getvalue()


def describe(media_type, data, model):
    """A written description of one picture, from `model` (it must accept images)."""
    import agentic_os
    r = agentic_os.client(model).messages.create(
        model=model, max_tokens=4000,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": media_type,
                                         "data": base64.b64encode(data).decode()}},
            {"type": "text", "text": DESCRIBE_PROMPT}]}])
    agentic_os._pay(model, *agentic_os._tokens(getattr(r, "usage", None)))
    return "".join(b.text for b in r.content if b.type == "text").strip()


def build_brief(files, folder, model, status=print, intro=None):
    """Markdown with every file's text and a description of every picture.

    files: uploaded files on disk (a zip counts as the readable files inside it). folder: where the cached
    picture descriptions are kept. model: vision model, or None if the provider has none (pictures are then
    listed, not described). status(text): progress for the person watching. intro: the heading and first
    line of the Markdown, if not the one for files attached to the idea."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    parts, pictures = [], 0
    for f in map(Path, files):
        try:
            items, note = unpack(f)
        except (zipfile.BadZipFile, OSError) as e:
            items, note = [], f"(could not be opened: {e})"
        if note:
            parts.append(f"### {f.name}\n\n{note}")
        for label, name, data in items:
            try:
                text, media = extract(name, data)
            except Exception as e:  # one broken file doesn't stop the rest
                parts.append(f"### {label}\n\n(could not be read: {e})")
                continue
            base = Path(label.replace(" › ", "-")).stem
            section = [f"### {label}"]
            if text is not None:
                text = text.strip()
                if len(text) > MAX_CHARS:
                    text = text[:MAX_CHARS] + f"\n\n[… cut: the full document is {len(text):,} characters]"
                section.append(text or "(no text found in this file)")
            for pic, pdata in media:
                plabel = label if text is None else f"{label} › {pic}"
                if pictures >= MAX_PICTURES:
                    section.append(f"#### Picture: {plabel}\n(not described: more than {MAX_PICTURES} pictures)")
                    continue
                try:
                    prepared = prepare_image(pdata)
                except Exception as e:
                    section.append(f"#### Picture: {plabel}\n(could not be opened: {e})")
                    continue
                if prepared is None:
                    continue  # icon-sized
                pictures += 1
                stem = base if text is None else f"{base}-{Path(pic).stem}"
                cache = folder / f"{safe_name(stem)}.{hashlib.sha1(pdata).hexdigest()[:8]}.description.md"
                if cache.exists():
                    desc = cache.read_text()
                elif model:
                    status(f"Reading picture {pictures}: {plabel}")
                    desc = describe(*prepared, model)
                    cache.write_text(desc)
                else:
                    desc = "(not described: the chosen provider has no model that can see pictures)"
                section.append(f"#### Picture: {plabel}\n{desc}")
            parts.append("\n\n".join(section))
    if not parts:
        return ""
    return ((intro or "## Attached material\nThe client attached these files with the idea. Pictures are written "
             "out as descriptions, so everyone can use them.") + "\n\n" + "\n\n".join(parts))
