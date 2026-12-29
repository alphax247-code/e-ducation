"""Upload storage. Files are checked by content signature and saved under random names."""
import hashlib
import os
import secrets
import zipfile

from ..core.compat import current_app, send_file

from ..db import one, run
from ..errors import ApiError, require
from ..validate import now

MIME = {
    "pdf": "application/pdf", "epub": "application/epub+zip", "mobi": "application/x-mobipocket-ebook",
    "djvu": "image/vnd.djvu", "txt": "text/plain", "md": "text/markdown",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "odt": "application/vnd.oasis.opendocument.text", "png": "image/png", "jpg": "image/jpeg",
    "zip": "application/zip",
}


def _looks_like(ext, path):
    with open(path, "rb") as fh:
        head = fh.read(80)
    if ext == "pdf":
        return head.startswith(b"%PDF-")
    if ext == "png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if ext == "jpg":
        return head.startswith(b"\xff\xd8\xff")
    if ext == "djvu":
        return head.startswith(b"AT&TFORM")
    if ext == "mobi":
        return head[60:68] == b"BOOKMOBI"
    if ext in ("txt", "md"):
        with open(path, "rb") as fh:
            sample = fh.read(65536)
        return b"\x00" not in sample
    if ext in ("epub", "docx", "odt", "zip"):
        if not zipfile.is_zipfile(path):
            return False
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
        return {"epub": "META-INF/container.xml", "docx": "word/document.xml",
                "odt": "content.xml"}.get(ext) in names | {None}
    return False


def save(upload, owner_id):
    require(upload and upload.filename, "Choose a file to upload.")
    original = os.path.basename(upload.filename.replace("\\", "/"))[-150:]
    ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""
    ext = {"jpeg": "jpg"}.get(ext, ext)
    require(ext in MIME, "Accepted formats: " + ", ".join(sorted(MIME)) + ".")
    stored = f"{secrets.token_hex(16)}.{ext}"
    path = os.path.join(current_app.config["DATA_DIR"], "files", stored)
    upload.save(path)
    try:
        size = os.path.getsize(path)
        require(size > 0, "That file is empty.")
        require(_looks_like(ext, path), f"The file content does not match the .{ext} format.")
    except (ApiError, zipfile.BadZipFile) as exc:
        os.remove(path)
        raise exc if isinstance(exc, ApiError) else ApiError("That file is damaged.")
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return run("INSERT INTO files(owner_id,stored,original,ext,size,sha256,created_at) VALUES (?,?,?,?,?,?,?)",
               owner_id, stored, original, ext, size, digest.hexdigest(), now()).lastrowid


def discard(file_id):
    """Remove the stored bytes of an upload whose transaction is about to be rolled back."""
    row = one("SELECT stored FROM files WHERE id=?", file_id)
    os.remove(os.path.join(current_app.config["DATA_DIR"], "files", row["stored"]))


def download(row):
    path = os.path.join(current_app.config["DATA_DIR"], "files", row["stored"])
    return send_file(path, mimetype=MIME[row["ext"]], as_attachment=True, download_name=row["original"])
