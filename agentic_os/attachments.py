"""Ideas can arrive as files: documents (text, Markdown, PDF, Word, PowerPoint) and pictures.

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
DOC_TYPES = {".pdf", ".docx", ".pptx"}
ACCEPT = sorted(set(IMAGE_TYPES) | TEXT_TYPES | DOC_TYPES)
MAX_FILE = 20 * 2**20        # bytes per uploaded file
MAX_TOTAL = 40 * 2**20       # bytes per run
MAX_CHARS = 60_000           # text kept from one document; the rest is cut with a note
MAX_PICTURES = 15            # pictures described per run (uploaded plus found in documents)
MIN_SIDE = 80                # smaller embedded images are icons, bullets and logos: skipped
MAX_SIDE = 1568              # longer side sent to the vision model; larger costs more and sees no more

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
    return "image" if ext in IMAGE_TYPES else "text" if ext in TEXT_TYPES else "doc" if ext in DOC_TYPES else None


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


def extract(path):
    """(text or None, [(picture name, bytes)]) for one uploaded file."""
    path = Path(path)
    ext, data = path.suffix.lower(), path.read_bytes()
    if ext in IMAGE_TYPES:
        return None, [(path.name, data)]
    if ext in TEXT_TYPES:
        return data.decode("utf-8", "replace"), []
    if ext == ".pdf":
        return _pdf(data)
    if ext in (".docx", ".pptx"):
        return _office(data, ext)
    raise ValueError(f"{path.name}: unsupported file type")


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


def build_brief(files, folder, model, status=print):
    """Markdown with every file's text and a description of every picture.

    files: uploaded files on disk. folder: where pictures found inside documents and the cached descriptions
    are kept. model: vision model, or None if the provider has none (pictures are then listed, not described).
    status(text): progress for the person watching."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    parts, pictures = [], 0
    for f in map(Path, files):
        text, media = extract(f)
        section = [f"### {f.name}"]
        if text is not None:
            text = text.strip()
            if len(text) > MAX_CHARS:
                text = text[:MAX_CHARS] + f"\n\n[… cut: the full document is {len(text):,} characters]"
            section.append(text or "(no text found in this file)")
        for name, data in media:
            label = name if text is None else f"{f.name} › {name}"
            if pictures >= MAX_PICTURES:
                section.append(f"#### Picture: {label}\n(not described: more than {MAX_PICTURES} pictures)")
                continue
            try:
                prepared = prepare_image(data)
            except Exception as e:
                section.append(f"#### Picture: {label}\n(could not be opened: {e})")
                continue
            if prepared is None:
                continue  # icon-sized
            pictures += 1
            stem = f.stem if text is None else f"{f.stem}-{Path(name).stem}"
            cache = folder / f"{safe_name(stem)}.{hashlib.sha1(data).hexdigest()[:8]}.description.md"
            if cache.exists():
                desc = cache.read_text()
            elif model:
                status(f"Reading picture {pictures}: {label}")
                desc = describe(*prepared, model)
                cache.write_text(desc)
            else:
                desc = "(not described: the chosen provider has no model that can see pictures)"
            section.append(f"#### Picture: {label}\n{desc}")
        parts.append("\n\n".join(section))
    if not parts:
        return ""
    return ("## Attached material\nThe client attached these files with the idea. Pictures are written out as "
            "descriptions, so everyone can use them.\n\n" + "\n\n".join(parts))
