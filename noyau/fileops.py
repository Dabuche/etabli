"""noyau.fileops : outils de lecture sécurisés (consigne 3a, partie 1).

Toutes les méthodes retournent une chaîne (jamais d'exception vers l'appelant) :
succès = texte utile ; refus de sécurité = "REFUSE: ..." ; autre échec = "ERREUR: ...".
Chaque appel est journalisé dans audit (action, cible, décision) sans contenu fichier.
"""
import difflib
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import threading
from datetime import datetime

from noyau import cmdguard, web
from noyau.policy import Denied

# Dossiers jamais parcourus ni montrés (bruit + sécurité)
IGNORED_DIRS = {".git", "__pycache__", "node_modules", ".venv-etabli"}   # .venv-etabli : copie d'environnement (Établi)
# Au-delà de cette taille un fichier est ignoré dans les recherches
MAX_SEARCH_BYTES = 1_000_000

DEFAULT_LIMITS = {
    "max_read_chars": 12_000,
    "max_file_bytes": 1_000_000,
    "max_results": 40,
}


def _duree(s):
    s = int(s)
    return f"{s // 3600} h {s % 3600 // 60:02d}" if s >= 3600 else (f"{s // 60} min" if s >= 120 else f"{s} s")


class FileOps:
    def __init__(self, policy, approver, audit, state_dir, workspace, limits=None):
        self.policy = policy
        self.approver = approver            # inutilisé en partie lecture
        self.audit = audit
        self.state_dir = state_dir
        self.workspace = os.path.realpath(workspace) if workspace else None
        self.limits = dict(DEFAULT_LIMITS)
        if isinstance(limits, dict):
            self.limits.update(limits)
        self._read_hashes = {}              # chemin réel -> sha256 de la dernière lecture
        self.stop_event = None              # levé par /stop : la commande en cours est arrêtée
        self.stop_commande = threading.Event()  # « arrêter ce programme » : la commande seule
        self.suivi = None                   # suivi(commande, sortie) : affichage en direct
        self.web_actif = lambda: False      # bouton Internet : relu avant, pendant, après chaque requête
        self.web_transport = None           # injection pour les tests
        self.web_resolveur = None
        self.web_cle = None                 # clé Tavily ; None = variable TAVILY_API_KEY
        self.permissif = False              # niveau Auto : autres programmes, python -m quelconque…

    # ----- enveloppe commune : jamais d'exception -----

    def _run(self, action, target, work):
        """Exécute work() : Denied -> REFUSE, autre exception -> ERREUR ; journalise."""
        try:
            out = work()
        except Denied as e:
            self._log(action, target, "deny")
            return f"REFUSE: {e.reason}"
        except Exception as e:  # contrat : aucune exception ne remonte
            self._log(action, target, "error")
            return f"ERREUR: {e}"
        self._log(action, target, "allow")
        return out

    def _log(self, action, target, decision):
        try:
            self.audit.log(action, target=target, decision=decision)
        except Exception:
            pass  # l'audit ne doit jamais faire échouer un outil

    # ----- petits helpers -----

    def _limit(self, name):
        return self.limits.get(name, DEFAULT_LIMITS[name])

    @staticmethod
    def _bad_arg(value, name):
        """Lève ValueError si la valeur n'est pas une chaîne non vide."""
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"argument {name} invalide (chaîne non vide attendue)")
        return value

    @staticmethod
    def _as_int(value, name, minimum=None):
        try:
            n = int(value)
        except (TypeError, ValueError):
            raise ValueError(f"{name} doit être un entier")
        if minimum is not None and n < minimum:
            raise ValueError(f"{name} doit être >= {minimum}")
        return n

    @staticmethod
    def _looks_binary(data):
        return b"\x00" in data[:8192]

    @staticmethod
    def _under(child, parent):
        c = os.path.normcase(os.path.realpath(child))
        p = os.path.normcase(os.path.realpath(parent))
        return c == p or c.startswith(p.rstrip("\\/") + os.sep)

    def _is_junction(self, entry):
        """Jonction Windows (sans la suivre) ; absente sur d'autres OS."""
        try:
            return (entry.is_dir(follow_symlinks=False)
                    and hasattr(os.path, "isjunction")
                    and os.path.isjunction(entry.path))
        except OSError:
            return False
    # ----- parcours de dossiers sûr -----

    def _walk(self, root, recursive=True, include_dirs=False):
        """Parcourt récursivement via os.scandir, SANS suivre jonctions/liens,
        en ignorant IGNORED_DIRS. Rend (entry, chemin_reel, chemin_relatif).
        Un dossier dont le chemin réel sort du périmètre de root est ignoré.
        include_dirs=True : rend aussi les dossiers (rel se termine par "/")."""
        stack = [(root, "")]
        while stack:
            dirpath, rel = stack.pop()
            try:
                with os.scandir(dirpath) as it:
                    entries = list(it)
            except OSError:
                continue
            for entry in entries:
                try:
                    if entry.is_symlink() or self._is_junction(entry):
                        continue                        # jamais suivre un lien/jonction
                    is_dir = entry.is_dir(follow_symlinks=False)
                    if is_dir and entry.name in IGNORED_DIRS:
                        continue
                    ereal = os.path.realpath(entry.path)
                    if not self._under(ereal, root):
                        continue                        # chemin réel hors périmètre
                    if is_dir:
                        if include_dirs:
                            yield entry, ereal, f"{rel}{entry.name}/"
                        if recursive:
                            stack.append((entry.path, f"{rel}{entry.name}/"))
                    else:
                        yield entry, ereal, f"{rel}{entry.name}"
                except OSError:
                    continue

    def _readable(self, ereal):
        """True si la politique autorise la lecture de ce fichier (sinon False)."""
        try:
            self.policy.resolve(ereal, "read")
            return True
        except Denied:
            return False

    def _listable(self, ereal):
        try:
            self.policy.resolve(ereal, "list")
            return True
        except Denied:
            return False

    def _list_dir(self, path, pattern, recursive, max_entries):
        real = self.policy.resolve(path, "list")
        if not os.path.isdir(real):
            raise ValueError("chemin inexistant ou pas un dossier")
        root = os.path.realpath(real)
        shown = []
        # les dossiers sont aussi montrés (suffixe "/") pour pouvoir explorer ;
        # ignorés : IGNORED_DIRS et ceux dont le chemin réel sort du périmètre
        for entry, ereal, rel in self._walk(root, recursive, include_dirs=True):
            if not (fnmatch.fnmatch(entry.name, pattern)
                    or fnmatch.fnmatch(rel, pattern)):
                continue
            if entry.is_file(follow_symlinks=False):
                if not self._readable(ereal):
                    continue                            # fichier refusé : jamais montré
            elif not self._listable(ereal):
                continue                                # dossier refusé ou masqué : jamais montré
            shown.append(rel + ("" if rel.endswith("/") else ""))
        shown.sort()
        extra = max(0, len(shown) - max_entries)
        shown = shown[:max_entries]
        out = "\n".join(shown)
        if extra:
            out += (f"\n… {extra} entrées de plus, "
                    f"utilise max_entries={max_entries + extra}")
        return out or "AUCUN_FICHIER"

    def list_files(self, path=".", pattern="*", recursive=False, max_entries=200):
        def work():
            self._bad_arg(path, "path")
            self._bad_arg(pattern, "pattern")
            n_ent = self._as_int(max_entries, "max_entries", minimum=1)
            return self._list_dir(path, pattern, bool(recursive), n_ent)
        return self._run("list_files", path, work)

    # ----- lecture -----

    def read_file(self, path, start_line=1, end_line=None, max_chars=None):
        def work():
            self._bad_arg(path, "path")
            n_chars = (self._limit("max_read_chars") if max_chars is None
                       else self._as_int(max_chars, "max_chars", minimum=1))
            n_start = self._as_int(start_line, "start_line", minimum=1)
            n_end = (None if end_line is None
                     else self._as_int(end_line, "end_line", minimum=1))
            if n_end is not None and n_end < n_start:
                raise ValueError("end_line < start_line")
            real = self.policy.resolve(path, "read")
            limit = self._limit("max_file_bytes")
            size = os.path.getsize(real)
            if size > limit:
                raise Denied("trop_gros",
                             f"fichier trop volumineux ({size} octets > {limit})")
            with open(real, "rb") as f:
                data = f.read(limit)
            if self._looks_binary(data):
                raise Denied("binaire", "fichier binaire : lecture refusée")
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                raise ValueError("fichier non décodable en UTF-8")
            # mémorise le hash pour l'étape édition (consigne 3b)
            self._read_hashes[real] = hashlib.sha256(data).hexdigest()
            lines = text.splitlines()
            total = len(lines)
            sel = lines[n_start - 1:n_end]
            width = max(4, len(str(min(total, n_end or total))))
            out, used = [], 0
            for i, line in enumerate(sel, start=n_start):
                piece = f"{i:>{width}}| {line}"
                if out and used + len(piece) + 1 > n_chars:
                    rest = total - (n_start + len(out) - 1)
                    out.append(f"… {rest} lignes de plus, "
                               f"utilise start_line={n_start + len(out)}")
                    break
                out.append(piece)
                used += len(piece) + 1
            if not out:
                return (f"… ligne {n_start} trop longue "
                        f"({len(sel[0])} caractères > max_chars={n_chars})")
            return "\n".join(out)
        return self._run("read_file", path, work)

    # ----- recherche -----

    def _search_walk(self, path, glob):
        """Rend les fichiers texte lisibles par la politique, filtrés par glob."""
        real = self.policy.resolve(path, "list")
        if not os.path.isdir(real):
            raise ValueError("chemin inexistant ou pas un dossier")
        root = os.path.realpath(real)
        for entry, ereal, rel in self._walk(root, recursive=True):
            if not (fnmatch.fnmatch(entry.name, glob)
                    or fnmatch.fnmatch(rel, glob)):
                continue
            try:
                if entry.stat().st_size > MAX_SEARCH_BYTES:
                    continue                            # gros fichiers ignorés
            except OSError:
                continue
            if not self._readable(ereal):
                continue
            try:
                with open(ereal, "rb") as f:
                    data = f.read(MAX_SEARCH_BYTES + 1)
                if self._looks_binary(data):
                    continue
                text = data.decode("utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            yield rel, text.splitlines()

    def search_files(self, query, path=".", glob="*", regex=False, max_results=None):
        def work():
            self._bad_arg(query, "query")
            self._bad_arg(glob, "glob")
            if "\x00" in query or "\x00" in glob:
                raise ValueError("argument contenant un octet NUL")
            if max_results is None:
                n_res = self._limit("max_results")
            else:
                n_res = self._as_int(max_results, "max_results", minimum=1)
            if regex:
                try:
                    matcher = re.compile(query)
                except re.error as e:
                    raise ValueError(f"regex invalide : {e}")
                hit = lambda line: matcher.search(line) is not None
            else:
                hit = lambda line: query in line
            results, truncated = [], False
            for rel, lines in self._search_walk(path, glob):
                for n, line in enumerate(lines, start=1):
                    if not hit(line):
                        continue
                    excerpt = line.strip()[:160]
                    results.append(f"{rel}:{n}: {excerpt}")
                    if len(results) >= n_res:
                        truncated = True
                        break
                if truncated:
                    break
            if truncated:
                results.append(f"… résultats tronqués à {n_res}, "
                               "précise le chemin ou le motif")
            return "\n".join(results) if results else "AUCUN_RESULTAT"
        return self._run("search_files", path, work)

    # motifs de symboles par extension : (kind, regex avec {n} = nom échappé)
    _SYMBOLS = (
        ((".py",), (("def", r"^\s*(?:async\s+)?def\s+{n}\s*\("),
                    ("class", r"^\s*class\s+{n}\b"))),
        ((".js", ".ts", ".jsx", ".tsx"),
         (("function", r"\bfunction\s+{n}\b"),
          ("class", r"\bclass\s+{n}\b"),
          ("const", r"\b(?:const|let|var)\s+{n}\b"))),
        ((".go",), (("func", r"\bfunc\s+(?:\([^)]*\)\s*)?{n}\b"),)),
        ((".rs",), (("fn", r"\bfn\s+{n}\b"),)),
        ((".java", ".cs"),
         (("class", r"\bclass\s+{n}\b"), ("method", r"\b{n}\s*\("))),
    )
    _KINDS = {"def", "class", "function", "const", "func", "fn", "method"}

    def search_symbols(self, name, path=".", kind=None):
        def work():
            self._bad_arg(name, "name")
            if kind is not None and kind not in self._KINDS:
                raise ValueError(f"type de symbole inconnu : {kind!r} "
                                 f"(attendus : {', '.join(sorted(self._KINDS))})")
            if not re.fullmatch(r"[\w$]+", name):
                raise ValueError("nom de symbole invalide")
            rx = re.compile(r"\b" + re.escape(name) + r"\b")
            results, truncated = [], False
            for rel, lines in self._search_walk(path, "*"):
                ext = os.path.splitext(rel)[1].lower()
                pats = [(k, re.compile(p.format(n=re.escape(name))))
                        for exts, items in self._SYMBOLS if ext in exts
                        for k, p in items if kind in (None, k)]
                if not pats:
                    continue
                for n, line in enumerate(lines, start=1):
                    if not rx.search(line):
                        continue
                    for k, kre in pats:
                        if kre.match(line) or kre.search(line):
                            results.append(f"{rel}:{n}: {k} {name}")
                            if len(results) >= self._limit("max_results"):
                                truncated = True
                            break
                    if truncated:
                        break
                if truncated:
                    break
            if truncated:
                results.append("… résultats tronqués, précise le chemin")
            return "\n".join(results) if results else "AUCUN_RESULTAT"
        return self._run("search_symbols", path, work)

    # ----- métadonnées -----

    def get_file_info(self, path):
        def work():
            self._bad_arg(path, "path")
            real = self.policy.resolve(path, "read")
            st = os.stat(real)
            droits = self.policy.effective_rights(path)
            parts = [f"taille={st.st_size} octets",
                     f"modifié={datetime.fromtimestamp(st.st_mtime).isoformat(timespec='seconds')}",
                     f"droits={droits}"]
            limit = self._limit("max_file_bytes")
            if st.st_size <= limit:
                with open(real, "rb") as f:
                    data = f.read(limit)
                if self._looks_binary(data):
                    parts.append("type=binaire")
                else:
                    try:
                        text = data.decode("utf-8")
                        parts.append(f"lignes={len(text.splitlines())}")
                        parts.append("hash=" + hashlib.sha256(data).hexdigest()[:12])
                    except UnicodeDecodeError:
                        parts.append("type=inconnu (non UTF-8)")
            else:
                parts.append(f"trop volumineux pour hash ({limit} octets max)")
            return ", ".join(parts)
        return self._run("get_file_info", path, work)

    # ----- écriture contrôlée (consigne 3b) -----

    @staticmethod
    def _sha(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    def _revalidate(self, real, expected_hash=None):
        """Juste avant d'écrire : re-résout read+write et revérifie le hash
        attendu (None = le fichier ne doit pas exister). Toute divergence -> Denied."""
        if expected_hash is None:
            # création : re-résoudre en mode « create » (lève si le fichier est apparu)
            try:
                self.policy.resolve(real, "create")
            except Denied:
                raise ValueError("le fichier existe au moment de l'écriture")
            return
        self.policy.resolve(real, "read")
        self.policy.resolve(real, "write")
        if not os.path.isfile(real):
            raise ValueError("fichier disparu avant l'écriture")
        with open(real, "rb") as f:
            if self._sha(f.read()) != expected_hash:
                raise ValueError("fichier modifié pendant l'approbation : rien n'est écrit")

    def _backup(self, real, before_bytes, after_bytes, kind):
        """Copie de sécurité sous state_dir/backups/<id>/ ; rend l'identifiant."""
        cid = datetime.now().strftime("%Y%m%d_%H%M%S_") + os.urandom(4).hex()
        bdir = os.path.join(os.path.realpath(self.state_dir), "backups", cid)
        os.makedirs(bdir, exist_ok=True)
        meta = {"kind": kind, "path": os.path.realpath(real),
                "hash_avant": self._sha(before_bytes) if before_bytes is not None else None,
                "hash_apres": self._sha(after_bytes),
                "date": datetime.now().isoformat(timespec="seconds")}
        with open(os.path.join(bdir, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)
        if before_bytes is not None:
            with open(os.path.join(bdir, "original"), "wb") as f:
                f.write(before_bytes)
        return cid

    def _atomic_write(self, real, data: bytes):
        """Fichier temporaire dans le même dossier puis os.replace (atomique).
        Refuse un lien physique (st_nlink>1) ; le chemin est revalidé juste avant."""
        st = os.stat(real)
        if st.st_nlink > 1:
            raise Denied("lien_physique", "lien physique (nlink > 1) : écriture refusée")
        d = os.path.dirname(real)
        tmp = os.path.join(d, f".hm_tmp_{os.urandom(8).hex()}")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                     | getattr(os, "O_BINARY", 0), 0o600)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, real)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # ----- create_file / edit_file / undo_change -----

    def _backups_dir(self):
        return os.path.join(os.path.realpath(self.state_dir), "backups")

    def _find_change(self, change_id):
        """Recherche une sauvegarde par id, ou la plus récente si change_id=None."""
        base = self._backups_dir()
        cands = []
        try:
            names = os.listdir(base)
        except OSError:
            names = []
        for name in names:
            try:
                with open(os.path.join(base, name, "meta.json"), encoding="utf-8") as f:
                    meta = json.load(f)
            except (OSError, ValueError):
                continue
            meta["id"] = name
            cands.append(meta)
        if change_id is not None:
            if not re.fullmatch(r"[\w.-]+", str(change_id)) or ".." in str(change_id):
                raise ValueError("change_id invalide")
            for m in cands:
                if m["id"] == change_id:
                    return m
            return None
        return max(cands, key=lambda m: m.get("date", "")) if cands else None

    def create_file(self, path, content):
        def work():
            self._bad_arg(path, "path")
            if not isinstance(content, str):
                raise ValueError("content doit être une chaîne")
            data = content.encode("utf-8")
            limit = self._limit("max_file_bytes")
            if len(data) > limit:
                raise Denied("trop_gros",
                             f"contenu trop volumineux ({len(data)} > {limit} octets)")
            real = self.policy.resolve(path, "create")   # existe -> refus, extension, grants
            parent = os.path.dirname(real)
            if not os.path.isdir(parent):
                # création de dossier parent : uniquement dans une zone d'écriture.
                # On re-résout le fichier (grants + refus durs sur tous les
                # composants, y compris le futur dossier) AVANT de créer quoi que
                # ce soit ; les droits du fichier couvrent ceux du dossier parent.
                self.policy.resolve(path, "create")
                os.makedirs(parent, exist_ok=True)
                real = self.policy.resolve(path, "create")   # revalidation après création
            if not self.approver("create", f"créer {os.path.basename(real)}",
                                 content[:300]):
                self._log("create_file", real, "rejected")
                return "REFUSE: création refusée par l'utilisateur"
            self._log("create_file", real, "approved")
            self._revalidate(real, expected_hash=None)    # juste avant : rien ne doit exister
            try:
                fd = os.open(real, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                           | getattr(os, "O_BINARY", 0), 0o644)
            except FileExistsError:
                raise Denied("deja_existant", "le fichier existe déjà")
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            cid = self._backup(real, None, data, "create")
            self._read_hashes[real] = self._sha(data)
            return f"OK créé (change_id={cid}, {len(data)} octets)"
        return self._run("create_file", path, work)

    def edit_file(self, path, old_text, new_text):
        def work():
            # 1) résolution read puis write
            self._bad_arg(path, "path")
            real = self.policy.resolve(path, "read")
            real = self.policy.resolve(real, "write")
            # 2) le fichier doit avoir été lu pendant la session
            if real not in self._read_hashes:
                raise ValueError("lis d'abord le fichier")
            limit = self._limit("max_file_bytes")
            size = os.path.getsize(real)
            if size > limit:
                raise Denied("trop_gros",
                             f"fichier trop volumineux ({size} > {limit} octets)")
            with open(real, "rb") as f:
                before = f.read()
            # 3) hash actuel == hash de la lecture
            if self._sha(before) != self._read_hashes[real]:
                raise ValueError("modifié depuis la lecture, relis-le")
            # encodage : UTF-8 obligatoire
            try:
                text = before.decode("utf-8")
            except UnicodeDecodeError:
                raise ValueError("fichier non décodable en UTF-8")
            # fins de ligne d'origine (CRLF conservées)
            eol = "\r\n" if "\r\n" in text else "\n"
            old = old_text.replace("\r\n", "\n").replace("\n", eol)
            # 4) old_text apparaît exactement une fois
            n = text.count(old)
            if n == 0:
                raise ValueError("old_text absent du fichier (0 occurrence)")
            if n > 1:
                raise ValueError(f"old_text apparaît {n} fois (exactement 1 attendue)")
            new = new_text.replace("\r\n", "\n").replace("\n", eol)
            after_text = text.replace(old, new, 1)
            # 5) diff unifié
            diff = "\n".join(difflib.unified_diff(
                text.splitlines(), after_text.splitlines(),
                fromfile=os.path.basename(real), tofile=os.path.basename(real),
                lineterm=""))
            # 6) approbation obligatoire
            title = f"modifier {os.path.basename(real)}"
            if not self.approver("edit", title, diff):
                self._log("edit_file", real, "rejected")
                return "REFUSE: modification refusée par l'utilisateur"
            self._log("edit_file", real, "approved")
            # 7) re-résolution + re-vérification du hash (concurrence)
            real2 = self.policy.resolve(real, "write")
            self._revalidate(real2, expected_hash=self._read_hashes[real])
            after = after_text.encode("utf-8")
            # 8) sauvegarde
            cid = self._backup(real2, before, after, "edit")
            # 9) écriture atomique (CRLF conservées : on écrit les octets)
            self._atomic_write(real2, after)
            # 10) relecture et vérification
            with open(real2, "rb") as f:
                if self._sha(f.read()) != self._sha(after):
                    raise ValueError("vérification post-écriture échouée")
            # 11) mise à jour du hash mémorisé
            self._read_hashes[real2] = self._sha(after)
            added = sum(1 for l in diff.splitlines()
                        if l.startswith("+") and not l.startswith("+++"))
            removed = sum(1 for l in diff.splitlines()
                          if l.startswith("-") and not l.startswith("---"))
            return f"OK change_id={cid} (+{added}/-{removed} lignes)"
        return self._run("edit_file", path, work)

    def undo_change(self, change_id=None):
        def work():
            rec = self._find_change(change_id)
            if rec is None:
                raise ValueError("aucune modification à annuler (change_id inconnu)")
            real = rec["path"]
            self.policy.resolve(real, "read")
            self.policy.resolve(real, "write")
            if rec["kind"] == "create":
                # seul cas de suppression autorisé : le fichier qu'on a créé lui-même,
                # et seulement s'il est inchangé depuis la création
                title = f"supprimer le fichier créé {os.path.basename(real)}"
                detail = (f"change_id={rec['id']} ; suppression seulement si "
                          "le fichier est inchangé depuis la création")
            else:
                title = f"restaurer {os.path.basename(real)}"
                detail = (f"change_id={rec['id']} ; restauration depuis la "
                          f"sauvegarde d'avant la modification")
            if not self.approver("undo", title, detail):
                self._log("undo_change", real, "rejected")
                return "REFUSE: annulation refusée par l'utilisateur"
            self._log("undo_change", real, "approved")
            if rec["kind"] == "create":
                if not os.path.isfile(real):
                    raise ValueError("le fichier créé n'existe plus")
                self._revalidate(real, expected_hash=rec["hash_apres"])
                os.remove(real)          # suppression autorisée par la spec (cas création)
                self._read_hashes.pop(real, None)
                return f"OK fichier créé supprimé (change_id={rec['id']})"
            # restauration d'une modification
            orig_path = os.path.join(self._backups_dir(), rec["id"], "original")
            if not os.path.isfile(orig_path):
                raise ValueError("sauvegarde introuvable")
            with open(orig_path, "rb") as f:
                orig = f.read()
            # le fichier doit être inchangé depuis la modification
            self._revalidate(real, expected_hash=rec["hash_apres"])
            self._atomic_write(real, orig)
            with open(real, "rb") as f:
                if self._sha(f.read()) != rec["hash_avant"]:
                    raise ValueError("vérification post-restauration échouée")
            self._read_hashes[real] = rec["hash_avant"]
            return f"OK restauré (change_id={rec['id']})"
        return self._run("undo_change", change_id or "derniere", work)

    # ----- commandes shell et git (consigne 3c) -----

    def _security(self):
        """security.json conservé par la politique (attribut public)."""
        sec = getattr(self.policy, "security", None)
        if not isinstance(sec, dict):
            raise ValueError("politique sans configuration security.json")
        return sec

    def run_command(self, command, timeout_s=None):
        """Valide via cmdguard (cwd = workspace), approbation humaine, puis
        exécute. Résultat compact : « exit=N » + sortie tronquée.
        `timeout_s` : durée maximale demandée (programmes longs), bornée par
        commands.timeout_max_s ; par défaut commands.timeout_s."""
        def work():
            self._bad_arg(command, "command")
            sec = self._security()
            if self.permissif:
                sec = dict(sec, commands=dict(sec.get("commands") or {}, permissif=True))
            verdict = cmdguard.validate(command, self.policy,
                                        cwd=self.workspace,
                                        security=sec)
            if not verdict.ok:
                # refus structurel : PAS d'approbation humaine
                raise Denied("commande_refusee", verdict.reason)
            delai = verdict.limits.get("timeout_s", 120)
            if timeout_s is not None:
                plafond = int((sec.get("commands") or {}).get("timeout_max_s", 14400))
                delai = max(delai, min(self._as_int(timeout_s, "timeout_s", 1), plafond))
            detail = subprocess.list2cmdline(verdict.argv)
            detail += f" ; durée max {_duree(delai)}"
            if verdict.warnings:
                detail += " ; warnings: " + "; ".join(verdict.warnings)
            if not self.approver("command", "exécuter une commande", detail):
                self._log("run_command", command, "rejected")
                return "REFUSE: commande refusée par l'utilisateur"
            self._log("run_command", command, "approved")
            self.stop_commande.clear()
            suivi = self.suivi
            r = cmdguard.run(verdict, cwd=self.workspace, timeout=delai,
                             stop_event=self.stop_event, stop_cmd=self.stop_commande,
                             suivi=(lambda t, n: suivi(command, t, n)) if suivi else None)
            lines = [f"exit={r['returncode']}"]
            if r["timed_out"]:
                lines.append(f"(délai de {_duree(delai)} dépassé, processus arrêté ; "
                             "relance avec timeout_s plus grand si le programme est long)")
            if r.get("stopped"):
                lines.append("(programme arrêté par l'utilisateur)")
            out = (r["output"] or "").strip()
            if out:
                lines.append(out)
            if r["truncated"]:
                lines.append("(sortie tronquée)")
            return "\n".join(lines)
        return self._run("run_command", command, work)

    def _web_appel(self, fn):
        """Exécute fn(annule, kw) seulement si Internet est ouvert ; le résultat est
        jeté si le bouton a été coupé entre-temps. Refus de la garde -> Denied."""
        if not self.web_actif():
            raise Denied("web_coupe", "accès internet coupé (bouton Internet)")
        kw = {}
        if self.web_transport is not None:
            kw["transport"] = self.web_transport
        if self.web_resolveur is not None:
            kw["resolveur"] = self.web_resolveur
        try:
            out = fn(lambda: not self.web_actif(), kw)
        except web.WebRefuse as e:
            if not self.web_actif():
                raise Denied("web_coupe", "accès internet coupé pendant la requête")
            raise Denied("web_refuse", str(e))
        if not self.web_actif():
            raise Denied("web_coupe", "accès internet coupé pendant la requête")
        return out

    def web_search(self, requete):
        """Recherche web (DuckDuckGo). Disponible seulement bouton Internet ouvert."""
        def work():
            self._bad_arg(requete, "requete")
            cle = self.web_cle if self.web_cle is not None else os.environ.get("TAVILY_API_KEY")
            return self._web_appel(
                lambda annule, kw: web.rechercher(requete, cle=cle, annule=annule, **kw))
        return self._run("web_search", str(requete)[:200], work)

    def web_fetch(self, url):
        """Lit une page web publique. Disponible seulement bouton Internet ouvert."""
        def work():
            self._bad_arg(url, "url")

            def lire(annule, kw):
                p = web.fetch(url, annule=annule, **kw)
                tete = f"[HTTP {p.statut}{', tronqué' if p.tronque else ''}]\n"
                return web.encadrer(tete + p.texte, p.url)
            return self._web_appel(lire)
        return self._run("web_fetch", str(url)[:200], work)

    def ask_claude(self, question):
        """Question d'aide à Claude (service externe) via le script configuré
        dans security.json (« ask_claude »). Désactivé par défaut ; chaque appel
        exige l'approbation humaine du texte exact envoyé. Le script applique
        son propre filtre de confidentialité et son plafond quotidien."""
        def work():
            self._bad_arg(question, "question")
            cfg = self._security().get("ask_claude") or {}
            script = cfg.get("script")
            if not cfg.get("enabled") or not script:
                raise Denied("ask_claude_desactive",
                             "appel à Claude désactivé (config/security.json)")
            if not os.path.isfile(script):
                raise ValueError("script d'aide introuvable")
            q = " ".join(str(question).split())[:cfg.get("max_chars", 4000)]
            detail = ("Ce texte sera envoyé à Claude (service externe Anthropic) :\n"
                      + q)
            if not self.approver("ask_claude", "demander de l'aide à Claude", detail):
                self._log("ask_claude", q[:80], "rejected")
                return "REFUSE: envoi refusé par l'utilisateur"
            self._log("ask_claude", q[:80], "approved")
            try:
                r = subprocess.run(
                    ["powershell", "-NoProfile", "-File", script, q],
                    stdin=subprocess.DEVNULL, capture_output=True, text=True,
                    encoding="utf-8", errors="replace",
                    timeout=cfg.get("timeout_s", 200),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except subprocess.TimeoutExpired:
                return "ERREUR: Claude n'a pas répondu à temps"
            out = (r.stdout or "").strip() or (r.stderr or "").strip()
            return out[:6000] or "(réponse vide)"
        return self._run("ask_claude", "question", work)

    def _git(self, args):
        """Valide + exécute une commande git en lecture seule. Lève ValueError
        en cas de refus, d'indisponibilité ou d'échec (=> ERREUR:)."""
        verdict = cmdguard.validate(subprocess.list2cmdline(args),
                                    self.policy, cwd=self.workspace,
                                    security=self._security())
        if not verdict.ok:
            raise ValueError(f"git indisponible ou commande refusée : {verdict.reason}")
        r = cmdguard.run(verdict, cwd=self.workspace)
        if r["returncode"] != 0:
            last = (r["output"] or "").strip().splitlines()
            detail = last[-1][:300] if last else "sortie vide"
            raise ValueError(f"git a échoué (exit={r['returncode']}) : {detail}")
        out = (r["output"] or "").strip()
        return out if out else "(sortie vide)"

    def git_status(self):
        """git status --short --branch, sans approbation (lecture seule)."""
        return self._run("git_status", "git status",
                         lambda: self._git(["git", "status", "--short", "--branch"]))

    def git_diff(self, path=None, staged=False):
        """git diff [--staged] [-- chemin], sans approbation (lecture seule)."""
        def work():
            args = ["git", "diff"]
            if staged:
                args.append("--staged")
            if path is not None:
                self._bad_arg(path, "path")
                args += ["--", path]
            return self._git(args)
        return self._run("git_diff", path or "diff complet", work)
