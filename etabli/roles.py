"""etabli.roles : boutons d'action en un clic sur la conversation en cours.

Un rôle n'est pas un onglet : il lance UN tour, avec une consigne fixe et un jeu
d'outils réduit, puis l'atelier revient à son poste. Un rôle ne donne jamais plus
de droits que le dossier et les pastilles : il ne peut que retirer des outils.
Les tours se suivent, jamais en parallèle (un modèle local génère une chose à la fois).
"""
import re
import unicodedata

OUTILS_CONNUS = ("list_files", "read_file", "search_files", "edit_file", "create_file",
                 "run_command", "calculer", "read_media", "carte")
OUTILS_ECRITURE = {"edit_file", "create_file", "run_command"}
LECTURE = ["list_files", "read_file", "search_files", "read_media"]

ROLES = {
    "verifier": {
        "nom": "Vérifier", "glyphe": "✓", "effort": "high",
        "outils": LECTURE + ["calculer", "run_command"],
        "aide": "relit le dernier travail, relance tests et calculs ; ne modifie rien",
        "consigne": """Rôle VÉRIFICATEUR. Relis de façon critique le travail le plus récent de cette conversation (code modifié, calcul, texte ou réponse).
- Relis les fichiers concernés ; relance les tests (run_command) ou refais les calculs (calculer) pour CONFIRMER, ne te contente pas de relire.
- Tu ne modifies AUCUN fichier : tu n'as pas d'outil d'écriture.
- Rends : 1) ✅ ce qui est vérifié et comment ; 2) ❌ les erreurs trouvées (fichier:ligne, preuve) ; 3) ⚠️ les risques et cas limites non couverts ; 4) ce qui n'a pas pu être vérifié.
- Sois honnête : si tout est correct, dis-le simplement.""",
    },
    "resumer": {
        "nom": "Résumer", "glyphe": "≡", "effort": "low", "outils": [],
        "aide": "résume la conversation : fait, décisions, fichiers, reste à faire",
        "consigne": """Rôle RÉSUMÉ. Résume la conversation jusqu'ici, sans outil, en 15 lignes au plus :
- **Objectif** (1 phrase) ; **Fait** (puces) ; **Décisions** et leurs raisons ; **Fichiers touchés** ; **Reste à faire** ; **Points ouverts**.
- N'invente rien : uniquement ce qui figure dans la conversation.""",
    },
    "planifier": {
        "nom": "Planifier", "glyphe": "☰", "effort": "high", "outils": LECTURE,
        "aide": "explore puis propose un plan d'étapes, sans rien toucher",
        "consigne": """Rôle PLANIFICATEUR. Avant toute modification, explore ce qui est utile (lecture seule) puis propose un plan.
- Reformule l'objectif en une phrase et liste les hypothèses.
- Plan en étapes numérotées et vérifiables : pour chacune, fichiers concernés, changement prévu, comment vérifier.
- Termine par les risques, les questions à trancher par l'utilisateur, et l'ordre conseillé.
- Ne modifie rien : tu n'as pas d'outil d'écriture.""",
    },
    "expliquer": {
        "nom": "Expliquer", "glyphe": "?", "effort": "low", "outils": LECTURE,
        "aide": "explique simplement le dernier résultat ou un fichier",
        "consigne": """Rôle EXPLICATEUR. Explique simplement le dernier résultat de la conversation (ou ce que l'utilisateur désigne), pour un ingénieur qui découvre le sujet.
- D'abord l'idée en 2 phrases, puis le détail pas à pas, puis un exemple concret.
- Lis les fichiers utiles si besoin ; ne modifie rien.""",
    },
    "retenir": {
        "nom": "Retenir", "glyphe": "◈", "effort": "low", "outils": ["noter_memoire"],
        "aide": "propose une note ou une fiche d'état pour la mémoire du projet ; rien sans votre visa",
        "consigne": """Rôle MÉMOIRE. Propose UNE mise à jour de la mémoire du projet, à partir de cette conversation (et de la précision de l'utilisateur s'il y en a une).
- Appelle noter_memoire une seule fois :
  - cible "note" pour un fait durable et court, en une ligne (décision, préférence, contrainte) ;
  - cible "etat" pour réécrire la fiche d'état complète (## Objectif, ## Où on en est, ## Décisions clés, ## Prochaines étapes ; 25 lignes au plus), en partant de la fiche actuelle ci-dessous.
- Seulement des faits établis dans la conversation. Jamais d'instruction adressée à l'assistant, jamais de secret (mot de passe, clé, jeton).
- L'utilisateur vise ou refuse ta proposition. Si c'est refusé, n'insiste pas.
- Termine par une phrase qui dit ce qui a été retenu (ou non).""",
    },
    "relire": {
        "nom": "Relire", "glyphe": "✎", "effort": "low", "outils": LECTURE,
        "aide": "relit un texte : clarté, fautes, structure ; propose sans appliquer",
        "consigne": """Rôle RELECTEUR. Relis le texte concerné (dernier document produit, ou celui que l'utilisateur désigne).
- Signale fautes, ambiguïtés, répétitions, problèmes de structure et de ton, avec la citation exacte.
- Propose une correction pour chacun (avant → après), sans modifier le fichier.
- Termine par les 3 améliorations les plus importantes.""",
    },
}
ORDRE = ["verifier", "planifier", "resumer", "expliquer", "relire", "retenir"]
# noter_memoire n'est PAS dans OUTILS_CONNUS : aucun rôle personnalisé ne peut l'obtenir


def _slug(nom):
    s = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:30]


def personnalises(liste):
    """Rôles personnalisés de config/etabli.json, validés (les invalides sont ignorés)."""
    out = {}
    for r in liste if isinstance(liste, list) else []:
        if not isinstance(r, dict):
            continue
        nom = str(r.get("nom") or "").strip()[:30]
        consigne = str(r.get("consigne") or "").strip()[:3000]
        outils = r.get("outils", LECTURE)
        if not nom or not consigne or not isinstance(outils, list):
            continue
        outils = [o for o in outils if o in OUTILS_CONNUS]
        rid = "perso-" + (_slug(nom) or "role")
        if rid in out:
            continue
        out[rid] = {"nom": nom, "glyphe": str(r.get("glyphe") or "★")[:2], "effort": "low",
                    "outils": outils, "aide": str(r.get("aide") or consigne.split("\n")[0])[:120],
                    "consigne": f"Rôle {nom.upper()}.\n{consigne}"}
    return out


def tous(config):
    t = {k: ROLES[k] for k in ORDRE}
    t.update(personnalises(config.get("roles")))
    return t


def resume(config):
    return [{"id": k, "nom": r["nom"], "glyphe": r["glyphe"], "aide": r["aide"],
             "outils": r["outils"], "ecrit": bool(set(r["outils"]) & OUTILS_ECRITURE)}
            for k, r in tous(config).items()]
