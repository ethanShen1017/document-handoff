"""Rehearse a scoped document handoff on a trusted local filesystem."""

import argparse
from collections import Counter
import hashlib
from html import escape
import io
import json
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, ZipFile, ZipInfo


MAX_BYTES = 8 * 1024 * 1024
REVIEWS = ("confirmed", "pending", "ambiguous")


def check_node(path, *, folder=False):
    info = path.lstat()
    expected = stat.S_ISDIR if folder else stat.S_ISREG
    if (not expected(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400
            or (not folder and info.st_nlink != 1)):
        raise ValueError("links and special files are unsupported")


def safe_label(name):
    if (not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,62}", name)
            or re.fullmatch(r"con|aux|prn|nul|com\d|lpt\d", name)):
        raise ValueError("invalid label")


def read_source(source, name, limit):
    if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_-]*\.(txt|csv|json)", name):
        raise ValueError("expected a simple local filename")
    safe_label(name.split(".")[0])
    path = source / name
    check_node(path)
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit or not data.decode("utf-8-sig").strip() or b"\0" in data:
        raise ValueError("invalid, empty or oversized text input")
    return data


def reader_index(rows, counts):
    body = [
        '<!doctype html><html lang="en"><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<title>Reading index</title><style>body{max-width:48rem;margin:4rem auto;'
        'padding:0 1rem;font:18px/1.6 system-ui;color:#142c32}a{color:#075a77}'
        'li{margin:1rem 0}small{color:#526266}h2{border-bottom:1px solid #b6d1cd}</style>',
        "<body><h1>Reading index</h1>",
        f"<p>{len(rows)} documents across {counts['sections']} sections. "
        f"{counts['attachment_files']} distinct attachment files.</p>",
        "<p>" + " · ".join(f"{counts[key]} {key}" for key in REVIEWS) + "</p>",
    ]
    for section in sorted({row["section"] for row in rows}):
        body.append(f"<h2>{escape(section)}</h2><ul>")
        for row in rows:
            if row["section"] != section:
                continue
            body.append(f'<li><a href="files/{row["file"]}">{escape(row["title"])}</a> '
                        f'<small>({row["review"]})</small>')
            for name in row["attachments"]:
                body.append(f'<br><a href="files/{name}">{name}</a>')
            body.append("</li>")
        body.append("</ul>")
    body.append("</body></html>")
    return "\n".join(body).encode("utf-8")


def prepare(source):
    manifest = read_source(source, "batch.json", 128 * 1024)
    plan = json.loads(manifest)
    if not isinstance(plan, dict) or set(plan) != {"documents"}:
        raise ValueError("invalid batch")
    rows = plan["documents"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 100:
        raise ValueError("expected 1 to 100 documents")
    files = {"batch.json": manifest}
    remaining = MAX_BYTES - len(manifest)
    reviews = Counter()
    docs = set()
    attachments = set()
    references = 0
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"title", "file", "section", "review", "attachments"}:
            raise ValueError("invalid document record")
        if any(not isinstance(row[k], str) or not row[k].strip() or len(row[k]) > 160
               for k in ("title", "section", "file", "review")):
            raise ValueError("invalid document field")
        if row["review"] not in REVIEWS or not row["file"].endswith(".txt") or row["file"] in docs:
            raise ValueError("bad review, file type or duplicate document")
        docs.add(row["file"])
        reviews[row["review"]] += 1
        refs = row["attachments"]
        if (not isinstance(refs, list) or len(refs) > 10
                or any(not isinstance(name, str) or not name.endswith(".csv") for name in refs)
                or len(set(refs)) != len(refs)):
            raise ValueError("expected up to ten distinct CSV attachments")
        references += len(refs)
        attachments.update(refs)
        for name in [row["file"], *refs]:
            if "files/" + name not in files:
                data = read_source(source, name, remaining)
                remaining -= len(data)
                files["files/" + name] = data
    counts = {"documents": len(docs), "sections": len({row["section"] for row in rows}),
              "attachment_references": references, "attachment_files": len(attachments),
              **{key: reviews[key] for key in REVIEWS}}
    files["index.html"] = reader_index(rows, counts)
    return files, counts


def backup(files):
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, content in sorted(files.items()):
            member = ZipInfo(name)
            member.create_system = 0
            member.compress_type = ZIP_STORED
            archive.writestr(member, content)
    return buffer.getvalue()


def package(source):
    files, counts = prepare(source)
    files["backup.zip"] = backup(files)
    fingerprints = {name: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                    for name, data in sorted(files.items())}
    receipt = {"version": 1, "counts": counts, "files": fingerprints}
    files["receipt.json"] = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode()
    return files, counts


def verify(folder, expected):
    check_node(folder, folder=True)
    check_node(folder / "files", folder=True)
    if {p.name for p in folder.iterdir()} != {"index.html", "batch.json", "files",
                                               "receipt.json", "backup.zip"}:
        raise ValueError("unexpected batch layout")
    wanted = {name for name in expected if name.startswith("files/")}
    if {"files/" + p.name for p in (folder / "files").iterdir()} != wanted:
        raise ValueError("unexpected document inventory")
    for name, data in expected.items():
        path = folder / name
        check_node(path)
        with path.open("rb") as stream:
            actual = stream.read(len(data) + 1)
        if actual != data:
            raise ValueError("readback mismatch")
        if name == "backup.zip":
            # Only parse a ZIP that already matches our deterministic, local reconstruction.
            with ZipFile(io.BytesIO(actual)) as archive:
                entries = set(expected) - {"backup.zip", "receipt.json"}
                if sorted(archive.namelist()) != sorted(entries):
                    raise ValueError("archive inventory mismatch")
                for key in entries:
                    if archive.read(key) != expected[key]:
                        raise ValueError("archive payload mismatch")


def handoff(source, approved, label, *, publish=False):
    safe_label(label)
    for root in (source, approved):
        check_node(root, folder=True)
    source, approved = source.resolve(strict=True), approved.resolve(strict=True)
    if source.is_relative_to(approved) or approved.is_relative_to(source):
        raise ValueError("source and approved folder must be disjoint")
    files, counts = package(source)
    target = approved / label
    action = "verified"
    if publish and not target.exists() and not target.is_symlink():
        with TemporaryDirectory(dir=approved) as temporary:
            stage = Path(temporary) / "payload"
            (stage / "files").mkdir(parents=True)
            for name, data in files.items():
                with (stage / name).open("xb") as stream:
                    stream.write(data)
            verify(stage, files)
            stage.rename(target)
        action = "published"
    verify(target, files)
    return {"status": action, "counts": counts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("publish", "verify"))
    parser.add_argument("source", type=Path)
    parser.add_argument("approved", type=Path)
    parser.add_argument("label")
    args = parser.parse_args()
    try:
        result = handoff(args.source, args.approved, args.label, publish=args.action == "publish")
    except (OSError, ValueError, RecursionError):
        parser.error("invalid input, missing file, unsafe path or readback mismatch")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
