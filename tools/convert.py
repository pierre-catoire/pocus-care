#!/usr/bin/env python3
"""Convert the POCUS-CARE Quarto textbook into Moodle Book import ZIPs.

One ZIP per part. Each section becomes one chapter (NN-slug.html) and its
media sit in the same folder. GIF clips become looping MP4 videos, large
images are resized. Usage: convert.py <textbook_dir> <out_dir>
"""
import json, re, shutil, subprocess, sys, zipfile
from pathlib import Path

import yaml
from bs4 import BeautifulSoup
from PIL import Image

SRC = Path(sys.argv[1]).resolve()
OUT = Path(sys.argv[2]).resolve()
MAXW = 1000

PART_SLUGS = {
    "Ultrasound physics": "physics",
    "Settings, orientation and manipulation": "orientation",
    "Abdomen": "abdomen",
    "Heart": "heart",
    "Lungs": "lungs",
    "Bones and soft tissues": "bones-soft-tissues",
    "Vessels and vascular procedures": "vascular",
}
CALLOUT_TITLES = {"tip": "Tip", "note": "Note", "important": "Important", "warning": "Warning", "caution": "Caution"}


def front_matter(text):
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    return (yaml.safe_load(m.group(1)) or {}, text[m.end():]) if m else ({}, text)


def convert_media(src_rel, media_dir, stats):
    """Copy/convert one media file; return (new_name, kind)."""
    src = (SRC / src_rel.lstrip("/")).resolve()
    if not src.exists():
        stats["missing"].append(src_rel)
        return None, None
    stem = re.sub(r"[^a-z0-9-]+", "-", src.stem.lower()).strip("-")
    prefix = src.parent.name
    if src.suffix.lower() == ".gif":
        name = f"{prefix}-{stem}.mp4"
        dst = media_dir / name
        if not dst.exists():
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(src), "-movflags", "+faststart",
                            "-pix_fmt", "yuv420p", "-vf", "scale='min(960,iw)':-2:flags=lanczos,pad=ceil(iw/2)*2:ceil(ih/2)*2",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-an", str(dst)], check=True)
            stats["gif_in"] += src.stat().st_size
            stats["mp4_out"] += dst.stat().st_size
        return name, "video"
    ext = src.suffix.lower()
    name = f"{prefix}-{stem}.webp"
    dst = media_dir / name
    if not dst.exists():
        im = Image.open(src)
        if getattr(im, "n_frames", 1) > 1:
            im.seek(0)
        im = im.convert("RGBA") if im.mode in ("P", "LA", "RGBA") else im.convert("RGB")
        if im.width > MAXW:
            im = im.resize((MAXW, round(im.height * MAXW / im.width)), Image.LANCZOS)
        im.save(dst, "WEBP", quality=80, method=6)
        stats["img_in"] += src.stat().st_size
        stats["img_out"] += dst.stat().st_size
    return name, "image"


def to_html(qmd_path, media_dir, stats):
    raw = qmd_path.read_text(encoding="utf-8")
    meta, body = front_matter(raw)
    title = meta.get("title", qmd_path.stem)
    bibs = [str(SRC / "references.bib")]
    if meta.get("bibliography"):
        bibs.append(str((qmd_path.parent / meta["bibliography"]).resolve()))
    cmd = ["pandoc", "-f", "markdown", "-t", "html5", "--citeproc", "--csl", str(SRC / "vancouver.csl"),
           "--wrap=none", "--metadata", "reference-section-title=References"]
    for b in bibs:
        cmd += ["--bibliography", b]
    html = subprocess.run(cmd, input=body, capture_output=True, text=True, check=True).stdout
    soup = BeautifulSoup(html, "html.parser")

    # Media: images and GIF clips.
    for img in soup.find_all("img"):
        if img.get("src", "").startswith("XXX"):
            continue
        name, kind = convert_media(img.get("src", ""), media_dir, stats)
        if not name:
            continue
        width = img.get("width") or (re.search(r"width:\s*(\d+)", img.get("style", "")) or [None, None])[1]
        if kind == "video":
            v = soup.new_tag("video", src=name, autoplay="autoplay", loop="loop", muted="muted",
                             playsinline="playsinline", controls="controls", preload="metadata")
            v["class"] = "mh-clip"
            v["title"] = img.get("alt", "")
            if width:
                v["width"] = re.sub(r"\D", "", str(width))
            img.replace_with(v)
            stats["clips"] += 1
        else:
            img["src"] = name
            img["class"] = "img-fluid mh-figure-img"
            img["loading"] = "lazy"
            if width:
                img["width"] = re.sub(r"\D", "", str(width))
            img.attrs.pop("style", None)
            stats["images"] += 1

    # Author placeholders ("XXX") -> visible "Figure to come" box.
    for img in soup.find_all("img", src=re.compile(r"^XXX")):
        box = soup.new_tag("div")
        box["class"] = "mh-placeholder"
        box.string = "Figure to come"
        img.replace_with(box)
    for p in soup.find_all("p"):
        if re.fullmatch(r"\[?\s*XXX\s*(figure|image)?\s*\]?", p.get_text(" ", strip=True), re.I):
            p["class"] = "mh-placeholder"
            p.string = "Figure to come"

    # Scheme-less external links (e.g. www.thepocusatlas.org).
    for a in soup.find_all("a", href=True):
        if a["href"].startswith("www."):
            a["href"] = "https://" + a["href"]
        if a["href"].startswith("http"):
            a["target"] = "_blank"
            a["rel"] = "noopener"

    # Quarto callouts -> Mehad boxes.
    for div in soup.find_all(["div", "section"], class_=re.compile(r"^callout-")):
        kind = next(c for c in div["class"] if c.startswith("callout-")).split("-", 1)[1]
        collapse = div.get("data-collapse") or div.get("collapse")
        first = div.find(re.compile(r"^h[1-6]$"))
        heading = first.get_text(" ", strip=True) if first else (div.get("title") or CALLOUT_TITLES.get(kind, "Note"))
        if first:
            first.decompose()
        inner = "".join(str(c) for c in div.contents)
        if collapse in ("true", "True"):
            new = BeautifulSoup(f'<details class="mh-callout mh-callout-{kind}"><summary>{heading}</summary>{inner}</details>', "html.parser")
        else:
            new = BeautifulSoup(f'<div class="mh-callout mh-callout-{kind}"><p class="mh-callout-title">{heading}</p>{inner}</div>', "html.parser")
        div.replace_with(new)

    # Quarto column layouts -> responsive grid.
    for div in soup.find_all("div"):
        ncol = div.get("data-layout-ncol") or div.get("layout-ncol")
        if ncol:
            div["class"] = (div.get("class") or []) + ["mh-cols", f"mh-cols-{ncol}"]
            for a in ("data-layout-ncol", "layout-ncol"):
                div.attrs.pop(a, None)
        if "column" in (div.get("class") or []):
            div["class"] = ["mh-col"]
            div.attrs.pop("style", None)
            div.attrs.pop("width", None)

    # Tables: Bootstrap styling + horizontal scroll on phones.
    for t in soup.find_all("table"):
        t["class"] = "table table-sm table-bordered mh-table"
        t.attrs.pop("style", None)
        for col in t.find_all("colgroup"):
            col.decompose()
        wrapper = soup.new_tag("div")
        wrapper["class"] = "table-responsive"
        t.wrap(wrapper)

    # References section.
    refs = soup.find(id="refs")
    if refs:
        refs["class"] = "mh-references"

    # Avoid a double "References" title when the chapter already has one.
    auto = soup.find(id="bibliography")
    if auto is not None:
        own = [h for h in soup.find_all(re.compile(r"^h[1-6]$")) if h is not auto and h.get_text(strip=True).lower() in ("references", "bibliography")]
        if own:
            auto.decompose()

    # Moodle shows the chapter title as h2: content headings start at h3.
    shift = {"h1": "h3", "h2": "h3", "h3": "h4", "h4": "h5", "h5": "h6"}
    for h in soup.find_all(list(shift)):
        h.name = shift[h.name]
    return title, str(soup)


def main():
    cfg = yaml.safe_load((SRC / "_quarto.yml").read_text())
    entries = cfg["book"]["chapters"]
    OUT.mkdir(parents=True, exist_ok=True)
    stats = {"gif_in": 0, "mp4_out": 0, "img_in": 0, "img_out": 0, "clips": 0, "images": 0, "missing": []}
    manifest = {"parts": []}

    # Presentation page (index.qmd) for the welcome section.
    welcome_dir = OUT / "welcome"
    welcome_dir.mkdir(exist_ok=True)
    t, h = to_html(SRC / "index.qmd", welcome_dir, stats)
    (welcome_dir / "welcome.html").write_text(h, encoding="utf-8")
    manifest["welcome"] = {"title": t, "file": "welcome/welcome.html"}

    for entry in entries:
        if not isinstance(entry, dict) or "part" not in entry:
            continue
        part = entry["part"]
        slug = PART_SLUGS[part]
        pdir = OUT / slug
        if pdir.exists():
            shutil.rmtree(pdir)
        pdir.mkdir()
        chapters = []
        objectives_html = None
        n = 0
        for rel in entry["chapters"]:
            title, html = to_html(SRC / rel, pdir, stats)
            if rel.endswith("objectives.qmd"):
                objectives_html = html
                continue
            n += 1
            fname = f"{n:02d}-{Path(rel).stem}.html"
            doc = f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>{title}</title></head><body>\n{html}\n</body></html>\n'
            (pdir / fname).write_text(doc, encoding="utf-8")
            chapters.append({"file": fname, "title": title})
        zpath = OUT / f"{slug}.zip"
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(pdir.iterdir()):
                z.write(f, f.name)
        manifest["parts"].append({"part": part, "slug": slug, "zip": zpath.name,
                                  "zip_bytes": zpath.stat().st_size, "chapters": chapters,
                                  "objectives_html": objectives_html})
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    stats["missing"] = sorted(set(stats["missing"]))
    print(json.dumps(stats, indent=1))
    for p in manifest["parts"]:
        print(f'{p["slug"]:22s} {len(p["chapters"])} chapters  {p["zip_bytes"]/1e6:.2f} MB')


if __name__ == "__main__":
    main()
