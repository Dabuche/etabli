"""Gestionnaire de contexte (hm/context.py).

Liste de messages OpenAI ; chaque message porte en plus _tokens et _meta
(type, clé, outil, résumé court) qui ne sont JAMAIS envoyés par messages().
Le goal (1re demande utilisateur) n'est jamais compressé. Pas d'appel LLM
dans compress() : stubs puis « journal compact », avec message explicatif.
"""


IMAGE_TOKENS = 800        # estimation prudente d'une image dans le contexte
KEEP_IMAGES = 4           # images récentes gardées ; les plus anciennes sont retirées


def _text_of(content):
    """Texte d'un contenu OpenAI : chaîne, ou liste de parties (texte + images)."""
    if isinstance(content, list):
        return " ".join(p.get("text", "") for p in content
                        if isinstance(p, dict) and p.get("type") == "text")
    return content or ""


class ContextManager:
    def __init__(self, n_ctx, count_tokens, reserve_response=2048,
                 safety_ratio=0.10, tool_result_max_tokens=1500,
                 keep_last_turns=4):
        self.n_ctx = n_ctx
        self._count_fn = count_tokens
        self.reserve = reserve_response
        self.safety = safety_ratio
        self.tool_result_max_tokens = tool_result_max_tokens
        self.keep_last_turns = keep_last_turns
        self._messages = []      # messages OpenAI + _tokens/_meta
        self._tok_cache = {}     # texte -> nombre de tokens
        self._seen_keys = set()  # clés d'outils déjà dans le contexte
        self._turn = 0           # compteur de tours (groupes assistant/outils)
        self.compressions = 0
        self._pending_images = []  # (légende, data-URI) en attente d'un flush

    # --- utilitaires internes ---
    def _count(self, text: str) -> int:
        """Nombre de tokens (cache par texte)."""
        if text not in self._tok_cache:
            self._tok_cache[text] = int(self._count_fn(text))
        return self._tok_cache[text]

    def _tokens_of(self, msg):
        c = msg.get("content")
        n = self._count(_text_of(c))
        if isinstance(c, list):
            n += IMAGE_TOKENS * sum(1 for p in c if isinstance(p, dict)
                                    and p.get("type") == "image_url")
        return n

    def _recount(self):
        for m in self._messages:
            m["_tokens"] = self._tokens_of(m)

    def _total(self) -> int:
        return sum(m["_tokens"] for m in self._messages)

    def _push(self, msg, mtype, tool=None, key=None, summary=""):
        msg["_meta"] = {"type": mtype, "key": key, "tool": tool,
                        "summary": summary, "turn": self._turn}
        msg["_tokens"] = self._tokens_of(msg)
        self._messages.append(msg)
        return msg

    # --- API publique : configuration ---
    def set_system(self, text):
        """Fixe (ou remplace) le message système en tête."""
        for m in self._messages:
            if m["_meta"]["type"] == "system":
                m["content"] = text
                m["_tokens"] = self._count(text)
                return
        self._push({"role": "system", "content": text}, "system")
        sys_msg = self._messages.pop()          # remise en tête
        self._messages.insert(0, sys_msg)

    def set_goal(self, text):
        """Fixe le goal (jamais compressé) ; remplace l'ancien s'il existe."""
        for m in self._messages:
            if m["_meta"]["type"] == "goal":
                m["content"] = text
                m["_tokens"] = self._count(text)
                return
        self._push({"role": "user", "content": text}, "goal")
    # --- API publique : ajout de messages ---
    def add_user(self, text):
        """Ajoute un message utilisateur (nouveau tour)."""
        self._turn += 1
        self._push({"role": "user", "content": text}, "user")

    def add_assistant(self, content, tool_calls=None):
        """Ajoute un message assistant (nouveau tour) ; tool_calls optionnel."""
        self._turn += 1
        msg = {"role": "assistant", "content": content or ""}
        if tool_calls:
            msg["tool_calls"] = tool_calls
        self._push(msg, "assistant")

    def _truncate(self, text):
        """Tronque à tool_result_max_tokens avec mention explicite. (texte, omis)
        La mention est comprise dans le budget (marge de 20 tokens)."""
        tok = self._count(text)
        if tok <= self.tool_result_max_tokens:
            return text, 0
        budget = max(0, self.tool_result_max_tokens - 20)
        keep_chars = max(0, int(len(text) * budget / tok))
        kept = text[:keep_chars]
        omis = tok - self._count(kept)
        note = f"\n[tronqué : {omis} tokens omis, précise start_line/end_line]"
        return kept + note, omis

    def add_tool_result(self, call_id, name, text, key=None):
        """Ajoute un résultat d'outil (rôle tool). Dédoublonne via `key`
        et tronque à tool_result_max_tokens avec mention explicite."""
        if key is not None and key in self._seen_keys:
            text = f"[déjà dans le contexte : {key}]"
        else:
            text, _ = self._truncate(text)
        if key is not None:
            self._seen_keys.add(key)
        summary = f"{name} : {text[:60]}"
        self._push({"role": "tool", "tool_call_id": call_id, "content": text},
                   "tool", tool=name, key=key, summary=summary)

    # --- images (vision) ---
    def queue_image(self, caption, data_uri):
        """Met une image en attente : elle n'entre dans le contexte qu'après TOUS
        les résultats d'outils du tour (flush_images), pour garder l'ordre
        assistant -> outils -> utilisateur exigé par les modèles de chat."""
        self._pending_images.append((str(caption), str(data_uri)))

    def flush_images(self):
        """Ajoute les images en attente (un message utilisateur) puis retire les
        plus anciennes au-delà de KEEP_IMAGES. Retourne le nombre ajouté."""
        if not self._pending_images:
            return 0
        parts = []
        for cap, uri in self._pending_images:
            parts.append({"type": "text", "text": f"[image] {cap}"})
            parts.append({"type": "image_url", "image_url": {"url": uri}})
        n = len(self._pending_images)
        caps = "; ".join(c for c, _ in self._pending_images)
        self._pending_images = []
        self._push({"role": "user", "content": parts}, "image",
                   summary=f"image(s) : {caps[:60]}")
        self._trim_images()
        return n

    def _trim_images(self):
        imgs = [m for m in self._messages if m["_meta"]["type"] == "image"
                and isinstance(m.get("content"), list)]
        total = sum(sum(1 for p in m["content"] if p.get("type") == "image_url")
                    for m in imgs)
        for m in imgs:
            if total <= KEEP_IMAGES:
                break
            k = sum(1 for p in m["content"] if p.get("type") == "image_url")
            m["content"] = "[image retirée du contexte : " + m["_meta"]["summary"] + "]"
            m["_tokens"] = self._count(m["content"])
            total -= k

    def seen(self, key) -> bool:
        """True si un résultat avec cette clé est déjà dans le contexte."""
        return key in self._seen_keys

    def note_decision(self, text):
        """Note une décision/objectif conservé à travers les compressions."""
        self._push({"role": "system", "content": f"[décision] {text}"},
                   "decision", summary=text[:60])

    def messages(self) -> list:
        """Format OpenAI prêt à envoyer : sans _tokens ni _meta."""
        return [{k: v for k, v in m.items() if not k.startswith("_")}
                for m in self._messages]

    # --- statistiques et seuil ---
    def stats(self) -> dict:
        """prompt_tokens = history + tool + system (somme cohérente).
        file_tokens est un sous-ensemble de tool_tokens (outil read_file)."""
        total = hist = tool = file_ = 0
        for m in self._messages:
            t = m["_tokens"]
            mtype = m["_meta"]["type"]
            total += t
            if mtype == "tool":
                tool += t
                if m["_meta"].get("tool") == "read_file":
                    file_ += t
            elif mtype != "system":
                hist += t
        usable = int(self.n_ctx * (1 - self.safety))
        return {"n_ctx": self.n_ctx, "prompt_tokens": total,
                "history_tokens": hist, "tool_tokens": tool,
                "file_tokens": file_, "reserve": self.reserve,
                "safety": self.safety, "free": max(0, usable - total),
                "used_pct": round(total / usable * 100, 1) if usable else 100.0,
                "compressions": self.compressions}

    def needs_compression(self) -> bool:
        """prompt_tokens + reserve > (n_ctx * (1 - safety_ratio)) * 0.85"""
        return self._total() + self.reserve > \
            int(self.n_ctx * (1 - self.safety)) * 0.85

    # --- compression (sans appel LLM) ---
    def _groups(self):
        """Groupe les messages par tour : liste de (start, end) dans _messages."""
        groups = []
        for i, m in enumerate(self._messages):
            turn = m["_meta"]["turn"]
            if groups and self._messages[groups[-1][0]]["_meta"]["turn"] == turn:
                groups[-1][1] = i + 1
            else:
                groups.append([i, i + 1])
        return [tuple(g) for g in groups]

    def compress(self, focus=None) -> str:
        """Compresse SANS appel LLM. Garde : system, goal, décisions,
        journal compact précédent, les keep_last_turns derniers tours.
        Étapes : 1) stubs d'une ligne pour les anciens résultats d'outils ;
        2) si insuffisant, fusion des vieux tours en « journal compact ».
        Un tool_call assistant et son résultat ne sont jamais séparés.
        Ajoute un message system explicatif (jamais silencieux) et le retourne.
        `focus` : consigne optionnelle (/compact <focus>) ajoutée aux décisions.
        """
        if focus:
            self.note_decision(f"consigne /compact : {focus}")
        msgs = self._messages
        groups = self._groups()
        # derniers tours à conserver
        keep_n = min(self.keep_last_turns, len(groups))
        cutoff = groups[-keep_n][0] if groups else len(msgs)
        old = msgs[:cutoff]
        protected = ("system", "goal", "decision", "journal", "notice")
        # étape 1 : stubs des anciens résultats d'outils
        for m in old:
            if m["_meta"]["type"] == "tool":
                tool = m["_meta"].get("tool") or "outil"
                m["content"] = f"[{tool} : ancien résultat retiré]"
        self._recount()
        merged = False
        # étape 2 : si insuffisant, fusion des vieux tours en journal compact
        if self.needs_compression():
            lignes = []
            for m in old:
                mt = m["_meta"]
                if mt["type"] in protected:
                    continue
                if mt["type"] == "tool":
                    lignes.append(f"- résultat {mt.get('tool')} : "
                                  f"{mt.get('summary', '')}")
                else:
                    role = "assistant" if mt["type"] == "assistant" else "utilisateur"
                    lignes.append(f"- {role} : {_text_of(m.get('content'))[:80]}")
            journal = {"role": "system",
                       "content": "Journal compact des échanges précédents :\n"
                                  + "\n".join(lignes),
                       "_meta": {"type": "journal", "key": None, "tool": None,
                                 "summary": "journal compact", "turn": -1},
                       "_tokens": 0}
            # retirer les vieux messages non protégés, insérer le journal
            kept = [m for i, m in enumerate(msgs)
                    if m["_meta"]["type"] in protected or i >= cutoff]
            insert_at = len([m for m in msgs[:cutoff]
                             if m["_meta"]["type"] in protected])
            kept.insert(insert_at, journal)
            self._messages = kept
            merged = True
            self._recount()
        texte = ("[Contexte compressé sans appel LLM : anciens résultats "
                 "d'outils remplacés par des stubs"
                 + (" et vieux tours fusionnés en journal compact" if merged else "")
                 + " ; system, goal, décisions et derniers tours conservés.]")
        self._push({"role": "system", "content": texte}, "notice",
                   summary="compression")
        self.compressions += 1
        return texte
