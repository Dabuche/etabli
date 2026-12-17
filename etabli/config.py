"""etabli.config : réglages (config/etabli.json), fusionnés avec les défauts."""
import json
import os
from urllib.parse import urlsplit

DEFAUTS = {
    # timeout_s : silence maximal du serveur (lecture d'un long prompt sur une machine chargée)
    "serveur": {"url": "http://127.0.0.1:8083", "timeout_s": 1800, "silence_flux_s": 180},
    "interface": {"port": 8787, "navigateur": "app", "theme": "jour"},
    # étapes d'un seul tour (appels au modèle, appels d'outils) : larges pour les longs travaux
    "agent": {"max_iterations": 1000, "max_outils": 3000, "max_jetons": 16384,
              "max_jetons_pensee": 24576},
    "contexte": {"reserve_reponse": 4096, "marge": 0.08, "max_jetons_outil": 1800,
                 "tours_gardes": 4, "max_jetons_piece": 3000,
                 # compaction quand le contexte (messages + outils + gabarit) dépasse cette part du -c
                 "seuil_compaction": 0.90},
    "calcul": {"python": ""},
    # mémoire de projet entre sessions (state/memoire/, hors de portée du modèle)
    "memoire": {"active": True, "max_caracteres": 6000, "sessions": 5, "max_condense": 60000},
    # carte des fichiers hors du dossier de travail (state/carte.db) ; répertoires choisis par l'utilisateur
    "carte": {"active": True, "racines": [], "definitions_auto": 50},
    # skills (skills/ et <dossier>/.etabli/skills/) : le modèle voit leur liste et choisit seul
    "skills": {"proposer_au_modele": True},
    "poste": "atelier",
    "niveau": "prudent",
    "recents": [],
    "lanceur": {"commande": "", "interpreteur": "auto", "env_conda": ""},
    "perimetres": {},
    # Python proposé au modèle, par dossier (normcase) : {"mode": sien|utiliser|copier, "source", "installer"}
    "environnements": {},
    "roles": [],               # rôles personnalisés : [{"nom", "consigne", "outils", "glyphe"}]          # dossier (normcase) -> {chemin relatif: "-" | "r" | "rw"}
}
NIVEAUX_MEMORISABLES = ("prudent", "equilibre")    # « confiance » et « auto » ne se mémorisent jamais


def _fusion(base, extra, chemin=""):
    for k, v in extra.items():
        if k not in base:
            raise ValueError(f"clé inconnue dans etabli.json : {chemin}{k}")
        if isinstance(base[k], dict):
            if not isinstance(v, dict):
                raise ValueError(f"{chemin}{k} : objet attendu")
            if not base[k]:                      # dictionnaire libre (ex. perimetres) : pris tel quel
                base[k] = v
            else:
                _fusion(base[k], v, f"{chemin}{k}.")
        else:
            base[k] = v


def charger(racine):
    cfg = json.loads(json.dumps(DEFAUTS))
    chemin = os.path.join(racine, "config", "etabli.json")
    if os.path.isfile(chemin):
        with open(chemin, encoding="utf-8") as f:
            _fusion(cfg, json.load(f))
    valider(cfg)
    return cfg


def valider(cfg):
    host = urlsplit(str(cfg["serveur"]["url"])).hostname
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("serveur.url : le modèle doit tourner sur cette machine (127.0.0.1)")
    p = cfg["interface"]["port"]
    if not isinstance(p, int) or not 1024 <= p <= 65535:
        raise ValueError("interface.port : entier entre 1024 et 65535")
    pm = urlsplit(str(cfg["serveur"]["url"])).port
    if pm is not None and pm == p:
        raise ValueError("le modèle et Établi ne peuvent pas écouter sur le même port")
    if cfg["niveau"] not in NIVEAUX_MEMORISABLES:
        cfg["niveau"] = "prudent"
    if not isinstance(cfg["recents"], list):
        cfg["recents"] = []
    if not isinstance(cfg["perimetres"], dict):
        cfg["perimetres"] = {}
    for k, v in list(cfg["perimetres"].items()):
        if not isinstance(v, dict) or any(m not in ("-", "r", "rw") for m in v.values()):
            cfg["perimetres"].pop(k)
    if not isinstance(cfg["environnements"], dict):
        cfg["environnements"] = {}
    for k, v in list(cfg["environnements"].items()):
        if not isinstance(v, dict) or v.get("mode") not in ("sien", "utiliser", "copier") \
                or not isinstance(v.get("source", ""), str):
            cfg["environnements"].pop(k)
    mem = cfg["memoire"]
    mem["active"] = bool(mem.get("active", True))
    for k, defaut, lo, hi in (("max_caracteres", 6000, 500, 40000), ("sessions", 5, 0, 30),
                              ("max_condense", 60000, 2000, 400000)):
        v = mem.get(k)
        mem[k] = min(hi, max(lo, v)) if isinstance(v, int) and not isinstance(v, bool) else defaut
    ca = cfg["carte"]
    ca["active"] = bool(ca.get("active", True))
    ca["racines"] = [r for r in ca.get("racines") or [] if isinstance(r, str) and r.strip()][:50]
    d = ca.get("definitions_auto")
    ca["definitions_auto"] = min(1000, max(0, d)) if isinstance(d, int) and not isinstance(d, bool) else 50
    lz = cfg["lanceur"]
    if lz.get("interpreteur") not in ("auto", "powershell", "cmd", "anaconda"):
        lz["interpreteur"] = "auto"
    for k in ("commande", "env_conda"):
        if not isinstance(lz.get(k), str):
            lz[k] = ""


def sauver_preferences(racine, cfg):
    """Mémorise poste, niveau (jamais « auto »), thème, dossiers récents, commande du modèle
    et l'interrupteur de la mémoire de projet."""
    chemin = os.path.join(racine, "config", "etabli.json")
    try:
        with open(chemin, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    data["poste"] = cfg["poste"]
    data["niveau"] = cfg["niveau"] if cfg["niveau"] in NIVEAUX_MEMORISABLES else "prudent"
    data.setdefault("interface", {})["theme"] = cfg["interface"]["theme"]
    data["interface"]["port"] = cfg["interface"]["port"]
    data.setdefault("serveur", {})["url"] = cfg["serveur"]["url"]
    data["recents"] = [r for r in cfg["recents"] if isinstance(r, dict)][:8]
    data["perimetres"] = cfg.get("perimetres", {})
    if not data["perimetres"]:
        data.pop("perimetres")
    data["environnements"] = cfg.get("environnements", {})
    if not data["environnements"]:
        data.pop("environnements")
    data.setdefault("memoire", {})["active"] = bool(cfg["memoire"]["active"])
    data.setdefault("skills", {})["proposer_au_modele"] = bool(cfg["skills"]["proposer_au_modele"])
    data.setdefault("carte", {}).update(active=bool(cfg["carte"]["active"]), racines=list(cfg["carte"]["racines"]))
    if cfg["lanceur"].get("commande"):
        data["lanceur"] = dict(cfg["lanceur"])
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, chemin)
