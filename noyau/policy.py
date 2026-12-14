"""noyau.policy : résolution de chemins Windows et droits (grants), refus durs prioritaires.

Le modèle ne décide jamais : chaque appelant passe par Policy.resolve avant d'agir.
Priorité : refus durs (security.json) > grants. En cas de doute : refuser.
"""
import ctypes
import fnmatch
import json
import os
import re
import stat

# Noms de périphériques réservés Windows (avec ou sans extension)
_RESERVED = {"CON", "PRN", "AUX", "NUL"}
_RESERVED |= {f"COM{i}" for i in range(1, 10)}
_RESERVED |= {f"LPT{i}" for i in range(1, 10)}

READ_OPS = ("read", "list")
WRITE_OPS = ("write", "create")
ALL_OPS = READ_OPS + WRITE_OPS + ("delete", "move")

# GetDriveTypeW : typage explicite (indispensable pour les chemins non-ASCII)
_k32 = ctypes.windll.kernel32
_k32.GetDriveTypeW.argtypes = [ctypes.c_wchar_p]
_k32.GetDriveTypeW.restype = ctypes.c_uint


class Denied(Exception):
    """Refus : .code (mot court) et .reason (message lisible, jamais de contenu fichier)."""

    def __init__(self, code: str, reason: str):
        self.code = code
        self.reason = reason
        super().__init__(reason)


class Policy:
    def __init__(self, grants, harness_dir, security=None, workspace=None,
                 workspace_mode="rw"):
        if workspace_mode not in ("r", "w", "rw"):
            raise ValueError("workspace_mode invalide")
        self.harness_dir = os.path.realpath(os.path.normpath(harness_dir))
        if security is None:
            # security.json à côté du package : harnais/config/security.json
            sec_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    "..", "config", "security.json")
            with open(sec_path, encoding="utf-8") as f:
                security = json.load(f)
        self.security = security
        # Dossiers refusés en dur, variables %...% développées, chemins réels
        self._deny_dirs = [os.path.realpath(os.path.normpath(os.path.expandvars(d)))
                           for d in security.get("deny_dirs", [])]
        self._name_patterns = security.get("deny_name_patterns", [])
        self._deny_write_dirs = {n.lower() for n in security.get("deny_write_dir_names", [])}
        self._write_exts = {e.lower() for e in security.get("write_extensions", [])}
        if workspace:
            # le workspace de session est un grant : même validation que GrantStore.add (pas de C:\, UNC, disque
            # réseau, refus dur, dossier du harnais, profil utilisateur entier)
            GrantStore(os.devnull, security=security, harness_dir=harness_dir)._resolve_new(workspace)
        self.workspace = os.path.realpath(workspace) if workspace else None
        # Grants normalisés (chemin réel absolu) ; fusion des modes en cas de doublon
        self.grants: list[tuple[str, str]] = []
        for path, mode in list(grants) + ([(workspace, workspace_mode)] if workspace else []):
            if mode not in ("r", "w", "rw"):
                raise ValueError(f"mode de grant invalide : {mode!r}")
            rp = os.path.realpath(os.path.normpath(path))
            for i, (gp, gm) in enumerate(self.grants):
                if gp == rp:
                    merged = "".join(sorted(set(gm) | set(mode)))
                    self.grants[i] = (gp, merged)
                    break
            else:
                self.grants.append((rp, mode))

    @classmethod
    def from_config(cls, config_dir, harness_dir, workspace=None, workspace_mode="rw"):
        """Lit config/security.json et config/grants.json (grants.json optionnel)."""
        with open(os.path.join(config_dir, "security.json"), encoding="utf-8") as f:
            security = json.load(f)
        grants = []
        gpath = os.path.join(config_dir, "grants.json")
        if os.path.exists(gpath):
            # fichier absent = aucun grant ; JSON corrompu = ValueError explicite,
            # jamais un grant implicite
            try:
                with open(gpath, encoding="utf-8") as f:
                    data = json.load(f)
            except ValueError as e:
                raise ValueError(f"grants.json corrompu : {e}") from e
            for g in data.get("grants", []):
                try:
                    grants.append((g["path"], g["mode"]))
                except (KeyError, TypeError):
                    raise ValueError("grants.json : entrée {path, mode} invalide")
        return cls(grants, harness_dir, security=security,
                   workspace=workspace, workspace_mode=workspace_mode)

    # ----- contrôles syntaxiques (avant toute résolution) -----

    @staticmethod
    def _syntax_check(path):
        """Rejette d'emblée les formes de chemin dangereuses ou ambiguës."""
        if not isinstance(path, str) or not path:
            raise Denied("chemin_vide", "chemin vide")
        if "\x00" in path:
            raise Denied("syntaxe", "chemin contenant un octet NUL")
        if path.startswith("\\\\") or path.startswith("//"):
            raise Denied("non_local", "chemin UNC / device interdit (\\\\, //)")
        if path.startswith("\\") or path.startswith("/"):
            raise Denied("racine_relative", "chemin relatif à la racine interdit")
        m = re.match(r"^([A-Za-z]):(.*)$", path, re.S)
        if m:
            rest = m.group(2)
            if not rest.startswith(("\\", "/")):
                raise Denied("drive_relatif", "chemin relatif au disque interdit")
            if ":" in rest:
                raise Denied("flux", "flux de données alternatif (:) interdit")
        elif ":" in path:
            raise Denied("flux", "caractère ':' interdit dans un chemin relatif")
        for comp in re.split(r"[\\/]", path):
            # « . » et « .. » sont permis (la résolution et les grants tranchent) ;
            # tout autre composant se terminant par un point ou un espace est rejeté
            if comp not in (".", "..") and comp != comp.rstrip(". "):
                raise Denied("nom_invalide", "espace ou point en fin de composant")
            if comp.split(".", 1)[0].upper() in _RESERVED:
                raise Denied("nom_reserve", f"nom de périphérique réservé : {comp!r}")

    # ----- résolution et comparaison -----

    @staticmethod
    def _real(path, base):
        """Chemin réel absolu. realpath résout jonctions et liens ; pour un fichier
        à créer (inexistant), le plus profond parent existant est résolu."""
        if not os.path.isabs(path):
            if not base:
                raise Denied("pas_de_base", "chemin relatif sans dossier de base")
            path = os.path.join(base, path)
        return os.path.realpath(path)

    @staticmethod
    def _under(child, parent):
        """True si child est parent ou sous-dossier de parent (jamais startswith :
        D:\\work2 n'est pas sous D:\\work)."""
        try:
            return os.path.commonpath([child, parent]) == parent
        except ValueError:  # disques différents, mélange relatif/absolu
            return False

    @staticmethod
    def _drive_ok(real):
        """Refuse les disques réseau (type 4) et les lecteurs inconnus (0/1)."""
        drive = os.path.splitdrive(real)[0]
        if not drive:
            raise Denied("lecteur_inconnu", "racine de disque absente")
        try:
            t = _k32.GetDriveTypeW(drive + os.sep)
        except OSError:
            raise Denied("lecteur_inconnu", f"lecteur {drive} non identifié")
        if t == 4:
            raise Denied("disque_reseau", f"lecteur réseau {drive} interdit")
        if t in (0, 1):
            raise Denied("lecteur_inconnu", f"lecteur {drive} de type inconnu")

    # ----- refus durs (emportent toujours sur les grants) -----

    def _hard_deny(self, real, op):
        """Lève Denied si un refus dur s'applique (chemin déjà résolu)."""
        if op in ("delete", "move"):
            raise Denied("operation_interdite", "suppression et déplacement toujours interdits")
        rc = os.path.normcase(real)
        if self._under(rc, os.path.normcase(self.harness_dir)):
            raise Denied("dossier_harnais", "dossier du harnais inaccessible")
        if rc == os.path.normcase("C:\\"):
            raise Denied("racine_systeme", "la racine du disque système est interdite")
        for d in self._deny_dirs:
            if self._under(rc, os.path.normcase(d)):
                raise Denied("dossier_protege", "dossier système / credentials protégé")
        for comp in re.split(r"[\\/]", real):
            if not comp:
                continue
            low = comp.lower()
            if any(fnmatch.fnmatch(low, p.lower()) for p in self._name_patterns):
                raise Denied("nom_secret", "nom correspondant à un motif de secret")
            if op in WRITE_OPS and low in self._deny_write_dirs:
                raise Denied("dossier_git", f"écriture dans {comp!r} interdite")
        if op in WRITE_OPS:
            name = os.path.basename(real)
            ext = os.path.splitext(name)[1].lower()
            if not ext and name.startswith(".") and "." not in name[1:]:
                ext = name.lower()  # cas ".gitignore" (pas d'extension au sens strict)
            if ext not in self._write_exts:
                raise Denied("extension_interdite", f"écriture vers {name!r} interdite (extension)")
            if os.path.exists(real):
                st = os.stat(real)
                if not stat.S_ISREG(st.st_mode):
                    raise Denied("pas_un_fichier", "la cible n'est pas un fichier régulier")
                if st.st_nlink > 1:
                    raise Denied("lien_physique", "lien physique (nlink > 1) : écriture refusée")

    def _grant_rights(self, real):
        """Union des modes des grants couvrant real (« - » si aucun)."""
        rc = os.path.normcase(real)
        modes = set()
        for gpath, mode in self.grants:
            if self._under(rc, os.path.normcase(gpath)):
                modes |= set(mode)
        return "".join(sorted(modes)) or "-"

    # ----- API publique -----

    def resolve(self, path, op, base=None):
        """Retourne le chemin réel absolu, ou lève Denied. op ∈ read|list|write|create|delete|move."""
        if op not in ALL_OPS:
            raise Denied("op_inconnu", f"opération inconnue : {op!r}")
        self._syntax_check(path)
        if base is None:
            base = self.workspace
        real = self._real(path, base)
        self._drive_ok(real)
        self._hard_deny(real, op)
        if op == "create":
            if os.path.lexists(real):
                raise Denied("deja_existant", "le fichier existe déjà")
        elif op == "write":
            if not os.path.isfile(real):
                raise Denied("introuvable", "le fichier doit exister et être un fichier régulier")
        needed = "r" if op in READ_OPS else "w"
        rights = self._grant_rights(real)
        if needed not in rights:
            raise Denied("hors_perimetre", "chemin hors des zones autorisées")
        return real

    def effective_rights(self, path):
        """« - », « r », « w » ou « rw ». Ne lève jamais. « - » si refus dur
        (vérifié avec l'opération la plus stricte, write)."""
        try:
            self._syntax_check(path)
            real = self._real(path, self.workspace or os.getcwd())
            self._drive_ok(real)
            # un dossier n'a pas d'extension : la liste blanche d'extensions (écriture) ne s'applique qu'aux fichiers
            self._hard_deny(real, "read" if os.path.isdir(real) else "write")
            return self._grant_rights(real)
        except Denied:
            return "-"
        except Exception:
            return "-"

    def describe(self):
        """Lignes lisibles pour /status : un grant par ligne + refus durs principaux."""
        lines = [f"grant : {p} ({m})" for p, m in self.grants]
        lines.append(f"refus dur : dossier du harnais ({self.harness_dir})")
        lines.append(f"refus dur : {len(self._deny_dirs)} dossiers système/credentials protégés")
        lines.append(f"refus dur : {len(self._name_patterns)} motifs de noms de secrets")
        lines.append("refus dur : écriture interdite dans "
                     + ", ".join(sorted(self._deny_write_dirs)))
        lines.append(f"refus dur : écriture limitée aux extensions "
                     f"({len(self._write_exts)} autorisées)")
        lines.append("refus dur : suppression et déplacement interdits")
        return lines

# ----- GrantStore : gestion de config/grants.json -----

def _load_security(security):
    """security.json : fourni, ou chargée à côté du package (config/security.json)."""
    if security is not None:
        return security
    sec_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "..", "config", "security.json")
    with open(sec_path, encoding="utf-8") as f:
        return json.load(f)


class GrantStore:
    """Lecture/écriture de grants.json, avec les mêmes validations que Policy
    (réutilise ses contrôles privés : syntaxe, lecteur, comparaisons)."""

    def __init__(self, grants_path, security=None, harness_dir=None):
        self.grants_path = os.path.abspath(grants_path)
        self.security = _load_security(security)
        self.harness_dir = (os.path.realpath(os.path.normpath(harness_dir))
                            if harness_dir else None)
        # Dossiers refusés en dur (variables %...% développées, chemins réels)
        self._deny_dirs = [os.path.realpath(os.path.normpath(os.path.expandvars(d)))
                           for d in self.security.get("deny_dirs", [])]
        self._name_patterns = self.security.get("deny_name_patterns", [])
        self._allow_sys_root = bool(self.security.get("allow_system_drive_root", False))
        self._sys_drive = os.environ.get("SystemDrive", "C:")

    # ----- lecture / écriture du fichier -----

    def _load(self):
        if not os.path.exists(self.grants_path):
            return []
        try:
            with open(self.grants_path, encoding="utf-8") as f:
                data = json.load(f)
        except ValueError as e:
            raise ValueError(f"grants.json corrompu : {e}") from e
        out = []
        for g in data.get("grants", []):
            try:
                out.append((g["path"], g["mode"]))
            except (KeyError, TypeError):
                raise ValueError("grants.json : entrée {path, mode} invalide")
        return out

    def _save(self, grants):
        parent = os.path.dirname(self.grants_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = self.grants_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"grants": [{"path": p, "mode": m} for p, m in grants]},
                      f, indent=2, ensure_ascii=False)
        os.replace(tmp, self.grants_path)  # écriture atomique

    def list(self):
        return self._load()

    # ----- validations d'un nouveau grant -----

    def _resolve_new(self, path):
        """Chemin réel absolu valide pour un grant, ou ValueError.
        Doit exister, être un dossier ou une racine de disque ; ni UNC, ni
        disque réseau, ni racine du disque système, ni refus dur."""
        try:
            Policy._syntax_check(path)
        except Denied as e:
            raise ValueError(f"chemin refusé : {e.reason}") from e
        if not os.path.isabs(path):
            raise ValueError("chemin relatif interdit (utiliser un chemin absolu)")
        real = os.path.realpath(path)
        try:
            Policy._drive_ok(real)
        except Denied as e:
            raise ValueError(f"lecteur refusé : {e.reason}") from e
        drive, tail = os.path.splitdrive(real)
        is_root = tail in ("\\", "/")
        if not os.path.isdir(real):
            raise ValueError(f"chemin inexistant ou non-dossier : {path!r}")
        if is_root and not self._allow_sys_root:
            if os.path.normcase(drive) == os.path.normcase(self._sys_drive):
                raise ValueError("racine du disque système interdite "
                                 "(allow_system_drive_root=false)")
        # refus durs : dossier du harnais, dossiers protégés, motifs de secrets
        rc = os.path.normcase(real)
        if self.harness_dir and Policy._under(rc, os.path.normcase(self.harness_dir)):
            raise ValueError("dossier du harnais interdit")
        for d in self._deny_dirs:
            if Policy._under(rc, os.path.normcase(d)):
                raise ValueError("dossier système / credentials protégé")
        for comp in re.split(r"[\\/]", real):
            if comp and any(fnmatch.fnmatch(comp.lower(), p.lower())
                            for p in self._name_patterns):
                raise ValueError(f"nom de secret refusé : {comp!r}")
        # trop large : le profil utilisateur lui-même ou un de ses parents (ex. C:\Users) donnerait accès à
        # tous les documents personnels ; il faut choisir un sous-dossier précis
        profil = os.environ.get("USERPROFILE")
        if profil and not is_root and Policy._under(os.path.normcase(os.path.realpath(profil)), rc):
            raise ValueError("dossier trop large (profil utilisateur ou parent) : choisissez un sous-dossier précis")
        return real

    # ----- API publique -----

    def add(self, path, mode):
        """Ajoute (ou remplace le mode d') un grant, puis sauvegarde.
        Lève ValueError si le chemin ou le mode est invalide."""
        if mode not in ("r", "w", "rw"):
            raise ValueError(f"mode invalide : {mode!r} (attendu r|w|rw)")
        real = self._resolve_new(path)
        grants = self._load()
        rc = os.path.normcase(real)
        for i, (p, m) in enumerate(grants):
            if os.path.normcase(os.path.realpath(p)) == rc:
                grants[i] = (real, mode)  # remplacement du mode si déjà présent
                self._save(grants)
                return
        grants.append((real, mode))
        self._save(grants)

    def remove(self, path):
        """Retire un grant ; True si présent (et supprimé), False sinon."""
        try:
            Policy._syntax_check(path)
        except Denied as e:
            raise ValueError(f"chemin refusé : {e.reason}") from e
        real = os.path.normcase(os.path.realpath(path))
        grants = self._load()
        kept = [(p, m) for p, m in grants
                if os.path.normcase(os.path.realpath(p)) != real]
        if len(kept) == len(grants):
            return False
        self._save(kept)
        return True
