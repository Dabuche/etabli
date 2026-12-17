"""hm/approval.py : niveaux de sécurité, couche AUTOUR de l'approbation humaine.

fileops appelle toujours `approver(kind, title, detail)`. Ici, `ApprovalPolicy`
décide, sans aucun appel au modèle (coût nul), s'il faut interrompre l'humain.
Elle ne lève JAMAIS un refus dur : policy.py et cmdguard.py (C: interdit,
secrets, dossier du harnais, shells, réseau, suppression…) passent avant et
restent intacts quel que soit le niveau."""
import os
import shlex

LEVELS = ("lecture", "prudent", "equilibre", "confiance", "auto")
LEVEL_LABELS = {"lecture": "Lecture seule", "prudent": "Prudent",
                "equilibre": "Équilibré", "confiance": "Confiance", "auto": "Auto"}
LEVEL_HELP = {
    "lecture": "aucune écriture ni commande",
    "prudent": "demande avant chaque écriture et commande",
    "equilibre": "accepte les modifications de fichiers, demande pour les commandes",
    "confiance": "accepte fichiers, scripts python, tests, outils et lectures git ; "
                 "demande pour pip install et les scripts à risque",
    "auto": "accepte tout ce que la garde laisse passer (fichiers, scripts, pip dans un venv) ; "
            "demande seulement pour les suppressions de fichiers (sauf ses propres tmp_*)",
}
_FILE_KINDS = ("create", "edit", "undo")
_GIT_READ = ("status", "diff", "log", "show")
_GIT_AUTO = _GIT_READ + ("ls-files", "rev-parse", "blame", "branch")
_TOOLS_AUTO = ("pytest", "ruff", "black", "mypy", "flake8", "where", "findstr", "tree")


def is_safe_command(detail):
    """Commande lanceur de tests ou lecture git, sans avertissement ni option
    exotique. `detail` = ligne de commande telle que l'affiche fileops."""
    try:
        text = str(detail)
        if "; warnings" in text or "\x00" in text:
            return False
        argv = shlex.split(text, posix=False)
    except Exception:
        return False
    if not argv:
        return False
    stem = os.path.splitext(os.path.basename(argv[0].strip('"')))[0].lower()
    if stem in ("python", "python3", "py"):
        return len(argv) >= 3 and argv[1] == "-m" and argv[2] in ("unittest", "pytest")
    if stem == "pytest":
        return True
    if stem == "git":
        return len(argv) >= 2 and argv[1] in _GIT_READ
    return False


def _git_writes(detail):
    """git qui modifie le dépôt (commit, restore, reset…) : demandé même en Auto."""
    try:
        argv = shlex.split(str(detail).split(" ; ")[0], posix=False)
    except Exception:
        return True
    if not argv:
        return True
    stem = os.path.splitext(os.path.basename(argv[0].strip('"')))[0].lower()
    return stem == "git" and (len(argv) < 2 or argv[1] not in _GIT_AUTO)


def deletes_files(kind, title, detail):
    """Action qui supprime des fichiers : annulation d'une création, ou script
    signalé par cmdguard (« suppression : os.remove »…). Toujours demandée."""
    if kind == "undo" and str(title).startswith("supprimer"):
        return True
    return kind == "command" and "suppression :" in str(detail)


def is_auto_command(detail):
    """Commande déjà validée par cmdguard que le mode Auto laisse passer :
    scripts/modules python, outils courants, git en lecture. Toujours demandé :
    avertissement (script à risque, pip qui télécharge), git qui écrit."""
    try:
        text = str(detail)
        if "; warnings" in text or "\x00" in text:
            return False
        argv = shlex.split(text, posix=False)
    except Exception:
        return False
    if not argv:
        return False
    stem = os.path.splitext(os.path.basename(argv[0].strip('"')))[0].lower()
    if stem in ("python", "python3", "py", "pythonw"):
        return len(argv) >= 2
    if stem == "git":
        return len(argv) >= 2 and argv[1] in _GIT_AUTO
    return stem in _TOOLS_AUTO


TMP_PREFIX = "tmp_"
_UNDO_TITLE = "supprimer le fichier créé "


def is_tmp_cleanup(kind, title):
    """Annulation d'une création dont le fichier s'appelle tmp_* : fichier jetable
    du modèle. fileops n'accepte ce cas que si le fichier est chez nous (politique
    d'accès), créé par le modèle et inchangé depuis (hash revérifié)."""
    t = str(title)
    return kind == "undo" and t.startswith(_UNDO_TITLE) and t[len(_UNDO_TITLE):].startswith(TMP_PREFIX)


class ApprovalPolicy:
    """Appelable comme un approver : policy(kind, title, detail) -> bool.

    ask(kind, title, detail) -> "oui" | "toujours" | "non"   (l'humain)
    show(kind, title, detail)                                 (info « accepté auto »)
    """

    def __init__(self, ask, show=None, level="prudent", audit=None):
        if level not in LEVELS:
            raise ValueError(f"niveau invalide : {level!r} ({'|'.join(LEVELS)})")
        self._ask, self._show, self._audit = ask, show, audit
        self.level = level
        self._rules = []          # clés mémorisées « toujours pour cette session »

    # ---- configuration
    def set_level(self, level):
        if level not in LEVELS:
            raise ValueError(f"niveau invalide : {level!r} ({'|'.join(LEVELS)})")
        self.level = level

    def list_rules(self):
        return [f"{k}: {v}" for k, v in self._rules]

    def forget_rules(self):
        self._rules = []

    # ---- décision
    @staticmethod
    def _key(kind, title, detail):
        return (kind, str(detail) if kind == "command" else str(title))

    def _auto(self, kind, title, detail, why):
        if self._show is not None:
            try:
                self._show(kind, title, detail)
            except Exception:
                pass
        if self._audit is not None:
            try:
                self._audit.log("auto_approve", target=str(title)[:120],
                                decision="approved", detail=f"{self.level} ({why})")
            except Exception:
                pass
        return True

    def __call__(self, kind, title, detail):
        if self.level == "lecture":
            return False
        if kind == "ask_claude":              # les données quittent la machine
            return self._ask(kind, title, detail) in ("oui", "toujours")
        key = self._key(kind, title, detail)
        if key in self._rules:
            return self._auto(kind, title, detail, "règle de session")
        if self.level == "auto" and is_tmp_cleanup(kind, title):
            return self._auto(kind, title, detail, "nettoyage tmp_")
        if deletes_files(kind, title, detail):  # suppression : demandée à tous les niveaux
            pass
        elif self.level in ("equilibre", "confiance", "auto") and kind in _FILE_KINDS:
            return self._auto(kind, title, detail, "fichier")
        elif self.level == "confiance" and kind == "command" and is_auto_command(detail):
            return self._auto(kind, title, detail, "commande validée")
        elif self.level == "auto" and kind == "command" and not _git_writes(detail):
            # déjà validée par cmdguard (exécutables, chemins, réseau, venv) : passe
            return self._auto(kind, title, detail, "commande validée par la garde")
        ans = self._ask(kind, title, detail)
        if ans == "toujours":
            self._rules.append(key)
            return True
        return ans == "oui"
