"""hm/preflight.py : vérifications de démarrage. Messages explicites en
français, AUCUNE réparation automatique."""
import json
import os
import sys

_DEFAULTS = {
    "server": {"base_url": "http://127.0.0.1:8083", "timeout_s": 300},
    "agent": {"mode": "code", "effort": "low", "max_iterations": 12,
              "max_tool_calls": 30, "max_tokens": 2048},
    "context": {"reserve_response": 2048, "safety_ratio": 0.10,
                "tool_result_max_tokens": 1500, "keep_last_turns": 4},
    "ui": {"think": "court", "theme": "cuivre"},
    "security": {"level": "prudent"},            # niveau mémorisé (jamais « auto »)
    "last": {"workspace": "", "rights": "rw"},   # dernier dossier de travail (panneau de lancement)
}
_MODES = ("ask", "code", "plan")
_EFFORTS = ("low", "high", "xhigh", "off")
_SEC_KEYS = ("deny_dirs", "deny_name_patterns", "deny_write_dir_names",
             "write_extensions", "commands")


def _is_loopback(url):
    """URL http vers 127.0.0.1 / localhost uniquement."""
    from urllib.parse import urlparse
    try:
        p = urlparse(url)
    except Exception:
        return False
    return p.scheme == "http" and p.hostname in ("127.0.0.1", "localhost")


def load_config(path):
    """Lit config.json, fusionne avec les défauts. ValueError explicite sur
    toute valeur invalide (aucune réparation silencieuse)."""
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    if not isinstance(raw, dict):
        raise ValueError("config.json doit contenir un objet JSON")
    cfg = json.loads(json.dumps(_DEFAULTS))  # copie profonde des défauts
    for section, values in raw.items():
        if section not in cfg:
            raise ValueError(f"section inconnue dans config.json : {section!r}")
        if not isinstance(values, dict):
            raise ValueError(f"section {section!r} : objet attendu")
        for key, val in values.items():
            if key not in cfg[section]:
                raise ValueError(f"clé inconnue {section!r}.{key!r}")
            cfg[section][key] = val
    a = cfg["agent"]
    if not isinstance(a["max_iterations"], int) or not 1 <= a["max_iterations"] <= 300:
        raise ValueError("agent.max_iterations : entier entre 1 et 300")
    if not isinstance(a["max_tool_calls"], int) or a["max_tool_calls"] < 1:
        raise ValueError("agent.max_tool_calls : entier >= 1")
    if not isinstance(a["max_tokens"], int) or a["max_tokens"] < 1:
        raise ValueError("agent.max_tokens : entier >= 1")
    if a["mode"] not in _MODES:
        raise ValueError(f"agent.mode invalide : {a['mode']!r} (ask|code|plan)")
    if a["effort"] not in _EFFORTS:
        raise ValueError(f"agent.effort invalide : {a['effort']!r} (low|high|xhigh|off)")
    s = cfg["server"]
    if not _is_loopback(str(s["base_url"])):
        raise ValueError("server.base_url : http://127.0.0.1 ou localhost uniquement")
    if not isinstance(s["timeout_s"], (int, float)) or s["timeout_s"] <= 0:
        raise ValueError("server.timeout_s : nombre > 0")
    c = cfg["context"]
    if not 0 < float(c["safety_ratio"]) < 1:
        raise ValueError("context.safety_ratio : strictement entre 0 et 1")
    if not isinstance(c["keep_last_turns"], int) or c["keep_last_turns"] < 1:
        raise ValueError("context.keep_last_turns : entier >= 1")
    u = cfg["ui"]
    if u["think"] not in ("off", "court", "full"):
        raise ValueError(f"ui.think invalide : {u['think']!r} (off|court|full)")
    if not isinstance(u["theme"], str):
        raise ValueError("ui.theme : chaîne attendue")
    if cfg["security"]["level"] not in ("lecture", "prudent", "equilibre"):
        raise ValueError("security.level invalide (lecture|prudent|equilibre ; "
                         "« auto » n'est jamais mémorisé)")
    la = cfg["last"]
    if not isinstance(la["workspace"], str):
        raise ValueError("last.workspace : chaîne attendue")
    if la["rights"] not in ("r", "w", "rw"):
        raise ValueError(f"last.rights invalide : {la['rights']!r} (r|w|rw)")
    return cfg


def check_python(res):
    if sys.version_info >= (3, 10):
        res.append(("ok", f"Python {sys.version.split()[0]} (>= 3.10 requis)"))
    else:
        res.append(("fail", f"Python {sys.version.split()[0]} : version >= 3.10 requise"))


def check_security(res, policy, harness_dir):
    sec = getattr(policy, "security", None)
    if sec is None:
        sec_path = os.path.join(harness_dir, "config", "security.json")
        try:
            with open(sec_path, encoding="utf-8") as f:
                sec = json.load(f)
        except Exception as e:
            res.append(("fail", f"config/security.json illisible : {e}"))
            return
    missing = [k for k in _SEC_KEYS if not isinstance(sec, dict) or k not in sec]
    if missing:
        res.append(("fail", "config/security.json : clés manquantes : "
                            + ", ".join(missing)))
    else:
        res.append(("ok", "config/security.json valide (clés requises présentes)"))


def check_server(res, config, client=None):
    from noyau.llm import LlamaClient
    srv = config["server"]
    try:
        caps = (client if client is not None
                else LlamaClient(srv["base_url"], timeout=min(srv["timeout_s"], 10))).capabilities()
    except Exception as e:
        res.append(("fail", f"serveur injoignable sur {srv['base_url']} : {e}"))
        return
    if not caps.get("ok"):
        res.append(("fail", f"serveur injoignable sur {srv['base_url']} : "
                            f"{caps.get('error') or 'réponse invalide'}"))
        return
    res.append(("ok", f"serveur joignable ({srv['base_url']})"))
    model = str(caps.get("model") or "").strip()
    if model:
        res.append(("ok", f"modèle présent : {model}"))
    else:
        res.append(("fail", "modèle absent : le serveur ne renvoie aucun nom de modèle"))
    n_ctx = int(caps.get("n_ctx") or 0)
    if n_ctx >= 8192:
        res.append(("ok", f"contexte serveur : {n_ctx} tokens (>= 8192)"))
    else:
        res.append(("warn", f"contexte serveur faible : {n_ctx} tokens (< 8192), "
                            "réponses tronquées possibles"))


def check_workspace(res, workspace, policy):
    if not workspace:
        res.append(("fail", "workspace non défini"))
        return
    if not os.path.exists(workspace):
        res.append(("fail", f"workspace inexistant : {workspace}"))
        return
    if not os.path.isdir(workspace):
        res.append(("fail", f"workspace n'est pas un dossier : {workspace}"))
        return
    rights = policy.effective_rights(workspace) if policy else "-"
    if rights == "-" and policy is not None:
        # Limite de policy.py : _hard_deny (op write) refuse tout dossier
        # existant (« pas_un_fichier »), donc effective_rights(dossier) est
        # toujours « - ». On sonde un fichier inexistant du workspace (extension
        # autorisée) pour vérifier que le dossier est bien couvert par un grant.
        probe = os.path.join(workspace, "hm_preflight_probe.md")
        if not os.path.exists(probe):
            rights = policy.effective_rights(probe)
    if not rights or rights == "-":
        res.append(("fail", f"workspace refusé par la politique de droits : {workspace}"))
    else:
        res.append(("ok", f"workspace autorisé ({rights}) : {workspace}"))


def check_state(res, harness_dir):
    state = os.path.join(harness_dir, "state")
    if not os.path.isdir(state):
        res.append(("fail", f"dossier state/ absent : {state}"))
        return
    if os.access(state, os.W_OK):
        res.append(("ok", "dossier state/ inscriptible"))
    else:
        res.append(("fail", f"dossier state/ non inscriptible : {state}"))


def check_all(config, harness_dir, workspace, policy, client=None):
    """Vérifications de démarrage. Retour : liste de (level, message) avec
    level ∈ ok|warn|fail. Aucune réparation automatique."""
    res = []
    check_python(res)
    # revalidation de la config (types et bornes), déjà faite par load_config
    try:
        if not isinstance(config, dict):
            raise ValueError("config n'est pas un dictionnaire")
        a = config.get("agent", {})
        if a.get("mode") not in _MODES or a.get("effort") not in _EFFORTS:
            raise ValueError("mode/effort invalide")
        if not 1 <= int(a.get("max_iterations", 0)) <= 300:
            raise ValueError("max_iterations hors bornes")
        if not _is_loopback(str(config.get("server", {}).get("base_url", ""))):
            raise ValueError("base_url non loopback")
        res.append(("ok", "config.json valide (types et bornes respectés)"))
    except Exception as e:
        res.append(("fail", f"config.json invalide : {e}"))
    check_security(res, policy, harness_dir)
    check_server(res, config, client=client)
    check_workspace(res, workspace, policy)
    check_state(res, harness_dir)
    return res