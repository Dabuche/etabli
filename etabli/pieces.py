"""etabli.pieces : fichiers déposés sur l'établi (glisser-déposer, coller).

Une pièce est copiée dans <dossier>/.etabli/pieces/ : l'utilisateur la retrouve,
et le modèle la lit avec ses outils habituels, sous la même politique.
Contrôles : taille, extension en liste blanche, signature (octets magiques)
cohérente avec l'extension, nom assaini, noms de secrets refusés.
"""
import base64
import fnmatch
import io
import os
import re
import uuid

MAX_OCTETS = 40 * 1024 * 1024
IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
          ".gif": "image/gif", ".webp": "image/webp", ".bmp": "image/bmp"}
TEXTES = {".txt", ".md", ".csv", ".tsv", ".json", ".py", ".ipynb", ".tex", ".bib", ".xml",
          ".yaml", ".yml", ".toml", ".ini", ".cfg", ".log", ".sql", ".r", ".m", ".js", ".ts",
          ".html", ".css", ".c", ".h", ".cpp", ".hpp", ".java", ".rs", ".go", ".sh", ".ps1"}
SIGNATURES = {
    ".png": [b"\x89PNG\r\n\x1a\n"], ".jpg": [b"\xff\xd8\xff"], ".jpeg": [b"\xff\xd8\xff"],
    ".gif": [b"GIF87a", b"GIF89a"], ".bmp": [b"BM"], ".pdf": [b"%PDF-"],
}


def _assainir(nom):
    nom = os.path.basename(str(nom or "").replace("\\", "/"))
    base, ext = os.path.splitext(nom)
    base = re.sub(r"[^\w.\- ]+", "_", base, flags=re.UNICODE).strip(" .")[:80] or "piece"
    ext = ext.lower()
    if base.upper() in {"CON", "PRN", "AUX", "NUL"} or re.fullmatch(r"(COM|LPT)\d", base.upper()):
        base = "_" + base
    return base, ext


def enregistrer(workspace, nom, data, deny_patterns=()):
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ValueError("fichier vide")
    if len(data) > MAX_OCTETS:
        raise ValueError(f"fichier trop gros ({len(data) // 1048576} Mo > {MAX_OCTETS // 1048576} Mo)")
    base, ext = _assainir(nom)
    if ext in IMAGES:
        genre = "image"
    elif ext == ".pdf":
        genre = "pdf"
    elif ext in TEXTES:
        genre = "texte"
    else:
        raise ValueError(f"type non accepté ({ext or 'sans extension'}) : images, PDF ou texte")
    sigs = SIGNATURES.get(ext)
    if sigs and not any(bytes(data[:16]).startswith(s) for s in sigs):
        raise ValueError("le contenu ne correspond pas à l'extension")
    if ext == ".webp" and not (data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
        raise ValueError("le contenu ne correspond pas à l'extension")
    if genre == "texte" and b"\x00" in data[:8192]:
        raise ValueError("fichier binaire refusé comme texte")
    nom_final = base + ext
    if any(fnmatch.fnmatch(nom_final.lower(), p.lower()) for p in deny_patterns):
        raise ValueError("nom de fichier protégé (secret) : renommez-le")
    dossier = os.path.join(workspace, ".etabli", "pieces")
    os.makedirs(dossier, exist_ok=True)
    chemin = os.path.join(dossier, nom_final)
    i = 2
    while os.path.lexists(chemin):
        chemin = os.path.join(dossier, f"{base}_{i}{ext}")
        i += 1
    fd = os.open(chemin, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o644)
    with os.fdopen(fd, "wb") as f:
        f.write(bytes(data))
    rel = os.path.relpath(chemin, workspace).replace("\\", "/")
    p = {"id": uuid.uuid4().hex[:12], "nom": os.path.basename(chemin), "rel": rel,
         "chemin": os.path.realpath(chemin), "genre": genre, "taille": len(data), "ext": ext}
    if genre == "pdf":
        p["pages"] = nb_pages(p["chemin"])
    return p


def nb_pages(chemin):
    try:
        import fitz  # pymupdf
        with fitz.open(chemin) as d:
            return d.page_count
    except Exception:  # noqa: BLE001
        pass
    try:
        from pypdf import PdfReader
        return len(PdfReader(chemin).pages)
    except Exception:  # noqa: BLE001
        return None


def extrait_pdf(chemin, max_car):
    """(texte du début, nombre de pages)."""
    total = nb_pages(chemin) or 0
    morceaux, n = [], 0
    try:
        import fitz
        with fitz.open(chemin) as d:
            for i, page in enumerate(d):
                t = f"[page {i + 1}]\n" + page.get_text().strip()
                morceaux.append(t)
                n += len(t)
                if n > max_car:
                    break
    except Exception:  # noqa: BLE001
        try:
            from pypdf import PdfReader
            for i, page in enumerate(PdfReader(chemin).pages):
                t = f"[page {i + 1}]\n" + (page.extract_text() or "").strip()
                morceaux.append(t)
                n += len(t)
                if n > max_car:
                    break
        except Exception:  # noqa: BLE001
            return "(texte illisible : utilisez read_media avec as_image=true)", total
    texte = "\n\n".join(morceaux)[:max_car]
    if len(texte.strip()) < 20:
        texte = "(peu ou pas de texte : PDF scanné ? utilisez read_media avec as_image=true)"
    return texte, total


def extrait_texte(chemin, max_car):
    with open(chemin, "rb") as f:
        raw = f.read(max_car * 4)
    t = raw.decode("utf-8", errors="replace")
    return t[:max_car] + ("\n[… tronqué, lisez la suite avec read_file]" if len(t) > max_car else "")


def data_uri_image(chemin, cote=1280):
    try:
        with open(chemin, "rb") as f:
            raw = f.read()
    except OSError:
        return None
    ext = os.path.splitext(chemin)[1].lower()
    mime = IMAGES.get(ext, "image/png")
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(raw))
        if max(im.size) > cote or ext in (".bmp", ".gif"):
            im.thumbnail((cote, cote))
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "JPEG", quality=88)
            raw, mime = buf.getvalue(), "image/jpeg"
    except Exception:  # noqa: BLE001
        if len(raw) > 3_000_000:
            return None
    return f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")
