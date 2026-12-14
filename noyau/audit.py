"""Journal d'audit (hm/audit.py) : une ligne JSON par événement.

Règles : jamais de contenu de fichier ; target/detail expurgés (clés API,
mots de passe, tokens, blocs de clés privées) ; max 500 caractères par champ ;
thread-safe ; ne lève JAMAIS d'exception vers l'appelant.
"""
import json
import os
import re
import threading
from datetime import datetime, timezone

MAX_LEN = 500

# Motifs sensibles → [REDACTED] (ordre : les plus spécifiques d'abord)
_PATTERNS = [
    # blocs de clés privées PEM (multi-lignes, DOTALL)
    (re.compile(r"-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----", re.S),
     "[REDACTED]"),
    (re.compile(r"-----BEGIN [^-]*PRIVATE KEY-----"), "[REDACTED]"),
    (re.compile(r"Bearer\s+\S+", re.I), "Bearer [REDACTED]"),
    (re.compile(r"\b(?:password|passwd|token|secret|api[_-]?key)\s*[=:]\s*\S+", re.I),
     "[REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"), "[REDACTED]"),
    (re.compile(r"\bghp_[A-Za-z0-9]{20,}"), "[REDACTED]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED]"),
]

_ALLOWED_DECISIONS = {"allow", "deny", "ask", "approved", "rejected", None}


def _scrub(value):
    """Expurge une chaîne : remplace les motifs sensibles, tronque à 500."""
    if value is None:
        return None
    s = str(value)
    for rx, repl in _PATTERNS:
        s = rx.sub(repl, s)
    return s[:MAX_LEN]


class Audit:
    """Journal JSONL. Toutes les écritures passent par log(), qui avale
    toute exception (l'audit ne doit jamais faire tomber l'appelant)."""

    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        self._lock = threading.Lock()

    def _ensure_dir(self):
        d = os.path.dirname(self.path)
        if d and not os.path.isdir(d):
            os.makedirs(d, exist_ok=True)

    def log(self, action, target=None, decision=None, result=None, detail=None):
        """Ajoute une ligne JSON {ts, action, target, decision, result, detail}.
        Ne lève jamais."""
        try:
            if decision not in _ALLOWED_DECISIONS:
                decision = str(decision)
            entry = {
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "action": _scrub(action),
                "target": _scrub(target),
                "decision": decision,
                "result": _scrub(result),
                "detail": _scrub(detail),
            }
            line = json.dumps(entry, ensure_ascii=False) + "\n"
            with self._lock:
                self._ensure_dir()
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(line)
        except Exception:
            pass  # l'audit échoue silencieusement, jamais bruyant

    def read_last(self, n=50):
        """Aide aux tests : n dernières lignes parsées (au plus n)."""
        try:
            with open(self.path, encoding="utf-8") as f:
                lines = f.read().splitlines()[-n:]
            return [json.loads(l) for l in lines if l.strip()]
        except Exception:
            return []