"""Client llama.cpp (hm/llm.py) : urllib.request uniquement, aucune dépendance.

Règles : seuls 127.0.0.1, localhost et ::1 sont acceptés comme hôte (ValueError
sinon). Les erreurs réseau/HTTP lèvent LlamaError (message court, sans en-têtes).
Un JSON d'arguments malformé ne lève jamais d'exception : parse_error est rempli.
"""
import json
import socket
import queue
import math
import re
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

_ALLOWED_HOSTS = {"127.0.0.1", "localhost", "::1"}


class LlamaError(Exception):
    """Erreur réseau/HTTP du serveur llama.cpp (message court)."""


class Reply:
    """Réponse assemblée d'un chat : contenu, raisonnement, appels d'outils..."""

    def __init__(self, content="", reasoning="", tool_calls=None,
                 finish_reason="stop", usage=None, timings=None,
                 parse_error=None, tok_per_s=None):
        self.content = content
        self.reasoning = reasoning
        self.tool_calls = tool_calls if tool_calls is not None else []
        self.finish_reason = finish_reason
        self.usage = usage if usage is not None else {}
        self.timings = timings if timings is not None else {}
        self.parse_error = parse_error
        self.tok_per_s = tok_per_s


def _check_host(url: str) -> str:
    """Vérifie que l'hôte est local ; retourne l'URL normalisée. ValueError sinon."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        raise ValueError(f"hôte invalide : {url}")
    if host is None or host not in _ALLOWED_HOSTS:
        raise ValueError(f"hôte non autorisé : {url} (seuls 127.0.0.1, localhost, ::1)")
    return url


def _raw_of(resp):
    """Retourne l'objet raw (SocketIO) sous le BufferedReader d'une réponse, ou None."""
    try:
        return getattr(resp.fp, "raw", None)
    except Exception:
        return None


def _stream_socket(resp):
    """Retourne le socket sous-jacent d'une réponse HTTP (ou None)."""
    raw = _raw_of(resp)
    try:
        return getattr(raw, "_sock", None)
    except Exception:
        return None


def _reset_read_timeout(resp):
    """Réarme la lecture après un timeout socket.

    SocketIO (Python >= 3.10) lève « cannot read from timed out object » sur
    toutes les lectures suivantes après un premier timeout : sans réarmement,
    la lecture par petits pas (0,2 s) ne fonctionnerait qu'une seule fois.
    """
    raw = _raw_of(resp)
    if raw is not None and hasattr(raw, "_timeout_occurred"):
        try:
            raw._timeout_occurred = False
        except Exception:
            pass


def _interrupt_connection(resp):
    """Débloque une lecture en cours depuis un autre thread (chien de garde).

    resp.close() seul ne débloque pas un recv() en attente : on coupe d'abord le
    socket sous-jacent (shutdown), la lecture bloquée échoue aussitôt, puis on ferme.
    """
    sock = _stream_socket(resp)
    if sock is not None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except Exception:
            pass
    try:
        resp.close()
    except Exception:
        pass


def _watch_connection(stop_event, done, resp):
    """Chien de garde (thread démon) : attend stop_event par pas de 0,2 s ;
    dès qu'il est levé, ferme la connexion pour débloquer une lecture en
    attente. S'arrête aussi dès que done est levé (fin normale du flux)."""
    while not done.is_set():
        if stop_event.wait(0.2):
            _interrupt_connection(resp)
            return


def _openai_messages(messages):
    """Normalise les messages au format OpenAI attendu par llama-server.

    Un appel d'outil interne {"id","name","arguments":dict} devient
    {"id","type":"function","function":{"name","arguments":"<json>"}} ; le format déjà conforme est conservé.
    """
    out = []
    for m in messages:
        calls = m.get("tool_calls") if isinstance(m, dict) else None
        if not calls:
            out.append(m)
            continue
        fixed = []
        for c in calls:
            if "function" in c:
                f = dict(c["function"])
                if not isinstance(f.get("arguments", ""), str):
                    f["arguments"] = json.dumps(f["arguments"], ensure_ascii=False)
                fixed.append({"id": c.get("id", ""), "type": "function", "function": f})
            else:
                args = c.get("arguments", {})
                if not isinstance(args, str):
                    args = json.dumps(args, ensure_ascii=False)
                fixed.append({"id": c.get("id", ""), "type": "function",
                              "function": {"name": c.get("name", ""), "arguments": args}})
        m2 = dict(m)
        m2["tool_calls"] = fixed
        out.append(m2)
    return out


class LlamaClient:
    """Client HTTP minimal pour llama.cpp server (stream SSE)."""

    def __init__(self, base_url="http://127.0.0.1:8083", timeout=300, silence_flux=180):
        self.base_url = _check_host(base_url).rstrip("/")
        self.timeout = timeout
        # silence maximal AU MILIEU d'une génération (après le premier octet reçu) : au-delà,
        # le serveur est figé et on rend la main plutôt que d'attendre `timeout` (30 min)
        self.silence_flux = silence_flux
        # requêtes courtes (/props, /tokenize, /slots) : jamais plus de quelques secondes,
        # sinon un serveur occupé ou figé bloquerait l'atelier sans moyen de l'arrêter
        self.timeout_court = 20
        self.model = None  # nom du modèle (informatif ; llama.cpp en a un seul)

    # ---------------------------------------------------------------- interne

    def _request(self, method, path, payload=None):
        """Requête HTTP simple (JSON aller/retour). LlamaError si échec."""
        url = self.base_url + path
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_court) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            e.close()
            raise LlamaError(f"HTTP {e.code} sur {path}") from None
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise LlamaError(f"erreur réseau sur {path} : {e}") from None

    def _post_stream(self, path, payload, stop_event=None):
        """Générateur : yield les lignes SSE (data: ...) d'un flux.

        L'ouverture ET la lecture se font dans un thread : pendant que le serveur lit
        un long prompt (aucun octet envoyé, parfois plusieurs minutes), stop_event
        reste entendu. self.timeout = silence maximal toléré du serveur.
        """
        url = self.base_url + path
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST",
                                     headers={"Content-Type": "application/json",
                                              "Accept": "text/event-stream"})
        # Lecture dans un thread démon + file : sous Windows, fermer un socket depuis un autre thread ne
        # débloque pas une lecture en cours ; la boucle principale reste donc réactive à stop_event sans
        # jamais changer le timeout du socket (qui corrompt le flux tamponné).
        q = queue.Queue()
        abandon = threading.Event()
        tenu = {}                                   # la réponse, dès qu'elle est ouverte

        def _reader():
            try:
                try:
                    resp = urllib.request.urlopen(req, timeout=self.timeout)
                except urllib.error.HTTPError as e:
                    e.close()
                    q.put(LlamaError(f"HTTP {e.code} sur {path}"))
                    return
                except (urllib.error.URLError, OSError) as e:
                    raison = getattr(e, "reason", e)
                    if isinstance(raison, (socket.timeout, TimeoutError)) or "timed out" in str(e):
                        q.put(LlamaError(f"le serveur n'a rien envoyé pendant {self.timeout} s sur {path} "
                                         "(prompt très long, machine chargée ou serveur occupé par une "
                                         "autre requête) ; augmentez serveur.timeout_s si besoin"))
                    else:
                        q.put(LlamaError(f"erreur réseau sur {path} : {e}"))
                    return
                tenu["resp"] = resp
                if abandon.is_set():
                    _interrupt_connection(resp)
                    return
                while not abandon.is_set():
                    line = resp.readline()
                    if line:
                        tenu["dernier"] = time.time()       # le flux a démarré : on surveille sa cadence
                    q.put(line)
                    if not line:
                        return
            except Exception as e:  # noqa: BLE001 - transmis à la boucle principale
                q.put(e)

        reader = threading.Thread(target=_reader, name="llm-reader", daemon=True)
        reader.start()
        try:
            while True:
                if stop_event is not None and stop_event.is_set():
                    return  # interruption demandée
                try:
                    item = q.get(timeout=0.2)
                except queue.Empty:
                    dernier = tenu.get("dernier")
                    if self.silence_flux and dernier and time.time() - dernier > self.silence_flux:
                        raise LlamaError(
                            f"le serveur ne produit plus rien depuis {int(time.time() - dernier)} s en pleine "
                            f"génération sur {path} (flux figé) ; connexion coupée. {self.diagnostic_slots()}")
                    continue
                if isinstance(item, LlamaError):
                    raise item
                if isinstance(item, Exception):
                    if stop_event is not None and stop_event.is_set():
                        return
                    raise LlamaError(f"connexion interrompue sur {path} : {item}") from None
                if not item:
                    return  # fin du flux
                try:
                    text = item.decode("utf-8").rstrip("\r\n")
                except UnicodeDecodeError:
                    continue
                if text.startswith("data:"):
                    yield text[5:].strip()
        finally:
            abandon.set()
            resp = tenu.get("resp")
            if resp is not None:
                if reader.is_alive():
                    # lecture encore bloquée : resp.close() attendrait le verrou du lecteur, donc on ferme en arrière-plan
                    threading.Thread(target=_interrupt_connection, args=(resp,), daemon=True).start()
                else:
                    _interrupt_connection(resp)

    def diagnostic_slots(self):
        """Une ligne sur l'état des slots du serveur (GET /slots), pour comprendre un blocage.
        Jamais d'exception : au pire un texte d'échec."""
        try:
            slots = self._request("GET", "/slots")
            if not isinstance(slots, list):
                return "état des slots : réponse inattendue"
            return "slots : " + " ; ".join(
                f"#{s.get('id')} {'occupé' if s.get('is_processing') else 'libre'}"
                + (f" ({(s.get('next_token') or [{}])[0].get('n_decoded', '?')} jetons produits)"
                   if s.get("is_processing") else "") for s in slots if isinstance(s, dict))
        except Exception as e:  # noqa: BLE001
            return f"état des slots indisponible ({e})"

    # ---------------------------------------------------------------- API publique

    def capabilities(self) -> dict:
        """{"ok","model","n_ctx","slots","has_tokenize","error"} via /props,
        /v1/models et POST /tokenize. Jamais d'exception : ok/error reflètent l'état."""
        out = {"ok": False, "model": "", "n_ctx": 0, "slots": 0,
               "has_tokenize": False, "error": None, "vision": False}
        try:
            props = self._request("GET", "/props")
        except LlamaError as e:
            out["error"] = str(e)
            return out
        dgs = props.get("default_generation_settings")
        if not isinstance(dgs, dict):
            dgs = {}
        # n_ctx : racine d'abord, puis default_generation_settings
        # (le vrai llama-server b12992 le met dans default_generation_settings)
        n_ctx = props.get("n_ctx") or props.get("ctx_size") or dgs.get("n_ctx")
        out["n_ctx"] = int(n_ctx or 0)
        mods = props.get("modalities")
        out["vision"] = bool(isinstance(mods, dict) and mods.get("vision"))
        # slots : racine d'abord (n_slots/parallel/total_slots), puis default_generation_settings
        slots = (props.get("n_slots") or props.get("parallel")
                 or props.get("total_slots") or dgs.get("total_slots")
                 or dgs.get("n_slots"))
        out["slots"] = int(slots or 0)
        # nom du modèle : model_alias d'abord (nom court servi par le vrai
        # serveur), sinon l'id de /v1/models, sinon le chemin réduit à son
        # nom de fichier. Chat() enverra ce nom court (self.model).
        out["model"] = str(props.get("model_alias") or "")
        path = str(props.get("model_path") or props.get("model") or "")
        try:
            models = self._request("GET", "/v1/models")
            data = models.get("data") or []
            if data and not out["model"]:
                out["model"] = str(data[0].get("id", ""))
        except LlamaError:
            pass
        if not out["model"] and path:
            out["model"] = path.replace("\\", "/").rstrip("/").split("/")[-1]
        if out["model"]:
            self.model = out["model"]  # chat() enverra ce nom court comme "model"
        # /tokenize : test d'existence
        try:
            r = self._request("POST", "/tokenize", {"content": "test"})
            out["has_tokenize"] = isinstance(r, dict) and "tokens" in r
        except LlamaError:
            out["has_tokenize"] = False
        out["ok"] = True
        return out

    def count_tokens(self, text) -> int:
        """POST /tokenize ; repli : ceil(len(text)/3.2) si indisponible."""
        try:
            r = self._request("POST", "/tokenize", {"content": text})
            toks = r.get("tokens")
            if isinstance(toks, list):
                return len(toks)
        except LlamaError:
            pass
        return math.ceil(len(text) / 3.2)

    def chat(self, messages, tools=None, max_tokens=2048, temperature=None,
             reasoning_effort="low", on_token=None, on_reasoning=None,
             stop_event=None) -> Reply:
        """Appel de chat en streaming SSE. Retourne un Reply assemblé.

        stop_event levé → ferme la connexion et retourne ce qu'on a avec
        finish_reason="interrupted". JSON d'arguments invalide → parse_error.
        """
        payload = {
            "model": self.model or "default",
            "messages": _openai_messages(messages),
            "stream": True,
            "stream_options": {"include_usage": True},
            "cache_prompt": True,
            "max_tokens": max_tokens,
            "reasoning_effort": reasoning_effort,
        }
        if tools:
            payload["tools"] = tools
        if temperature is not None:
            payload["temperature"] = temperature
        if reasoning_effort == "off":
            # "off" : les deux indicateurs ensemble (spec)
            payload["chat_template_kwargs"] = {"enable_thinking": False}

        chunks = []
        t0 = time.time()
        for raw in self._post_stream("/v1/chat/completions", payload, stop_event):
            if raw == "[DONE]":
                continue
            chunks.append(raw)
            # callbacks en direct (console) : contenu visible et raisonnement
            try:
                obj = json.loads(raw)
            except ValueError:
                continue
            for choice in obj.get("choices") or []:
                delta = choice.get("delta") or {}
                if delta.get("content") and on_token is not None:
                    on_token(delta["content"])
                if delta.get("reasoning_content") and on_reasoning is not None:
                    on_reasoning(delta["reasoning_content"])

        asm = _assemble(chunks)
        tool_calls = asm["tool_calls"]
        parse_error = asm["parse_error"]
        if not tool_calls:
            # repli : le modèle a peut-être écrit les appels dans le texte
            fb, perr = _parse_fallback_tool_calls(asm["content"])
            if fb:
                tool_calls = fb
            if perr:
                parse_error = perr

        interrupted = stop_event is not None and stop_event.is_set()
        finish = "interrupted" if interrupted else asm["finish_reason"]
        timings = asm["timings"]
        tok_per_s = timings.get("predicted_per_second")
        if tok_per_s is None:
            # calcul : tokens de complétion / secondes écoulées
            elapsed = max(time.time() - t0, 1e-6)
            ntok = (asm["usage"] or {}).get("completion_tokens")
            if ntok:
                tok_per_s = ntok / elapsed
        return Reply(content=asm["content"], reasoning=asm["reasoning"],
                     tool_calls=tool_calls, finish_reason=finish,
                     usage=asm["usage"], timings=timings,
                     parse_error=parse_error, tok_per_s=tok_per_s)

# ------------------------------------------------------------- parsing hors flux

# Marqueurs de repli : le modèle écrit parfois un bloc tool_call encadré
# (ouverture = "<" + "tool_call>" ; fermeture = "</" + "tool_call>") ou un
# bloc <function=nom><parameter=cle>valeur</parameter></function> dans le texte
# au lieu des tool_calls natifs. Les marqueurs sont assemblés par concatenation.
_TC = "tool_call"
_RX_TOOL = re.compile(r"<" + _TC + r">\s*(\{.*?\})\s*</" + _TC + r">", re.S)
_RX_FUNC = re.compile(r"<function=([^>]+)>(.*?)</function>", re.S)
_RX_PARAM = re.compile(r"<parameter=([^>]+)>(.*?)</parameter>", re.S)


def _parse_fallback_tool_calls(content):
    """Extrait des tool_calls du texte brut si le modèle n'a pas utilisé
    tool_calls natifs. Formats :
      1) <" + "tool_call>{"name":..,"arguments":{..}}</" + "tool_call>
      2) <function=nom><parameter=cle>valeur</parameter></function>
    Retourne (calls, parse_error) ; jamais d'exception.
    """
    calls = []
    parse_error = None
    text = content or ""

    # Format 1 : bloc tool_call encadré (voir _RX_TOOL ci-dessus)
    for m in _RX_TOOL.finditer(text):
        raw = m.group(1)
        try:
            obj = json.loads(raw)
        except (ValueError, TypeError):
            parse_error = "JSON d'arguments invalide (repli)"
            continue
        if not isinstance(obj, dict):
            parse_error = "JSON d'arguments invalide (repli)"
            continue
        args = obj.get("arguments")
        if not isinstance(args, dict):
            args = {}
        calls.append({"id": obj.get("id") or f"fallback_{len(calls)}",
                      "name": str(obj.get("name", "")),
                      "arguments": args})

    # Format 2 : <function=nom><parameter=cle>valeur</parameter></function>
    for m in _RX_FUNC.finditer(text):
        name = m.group(1).strip()
        args = {}
        for pm in _RX_PARAM.finditer(m.group(2)):
            args[pm.group(1).strip()] = pm.group(2).strip()
        calls.append({"id": f"fallback_{len(calls) + len(_RX_TOOL.findall(text))}",
                      "name": name, "arguments": args})
    return calls, parse_error


def _assemble(chunks):
    """Assemble des chunks SSE (lignes 'data:' déjà décodées, sans le préfixe).

    Retourne un dict : content, reasoning, tool_calls (arguments JSON parsés),
    finish_reason, usage, timings, parse_error. Jamais d'exception : un chunk
    illisible est ignoré ; des arguments JSON invalides → parse_error.
    """
    content_parts = []
    reasoning_parts = []
    calls = {}      # index -> {"id", "name", "args": [fragments]}
    finish_reason = None
    usage = {}
    timings = {}
    parse_error = None

    for raw in chunks:
        if not raw or raw == "[DONE]":
            continue
        try:
            chunk = json.loads(raw)
        except (ValueError, TypeError):
            continue
        if not isinstance(chunk, dict):
            continue
        if isinstance(chunk.get("usage"), dict) and chunk["usage"]:
            usage = chunk["usage"]
        if isinstance(chunk.get("timings"), dict):
            timings = chunk["timings"]
        for choice in chunk.get("choices") or []:
            if not isinstance(choice, dict):
                continue
            if choice.get("finish_reason"):
                finish_reason = choice["finish_reason"]
            delta = choice.get("delta") or {}
            if delta.get("content"):
                content_parts.append(delta["content"])
            if delta.get("reasoning_content"):
                reasoning_parts.append(delta["reasoning_content"])
            for tc in delta.get("tool_calls") or []:
                if not isinstance(tc, dict):
                    continue
                idx = tc.get("index", 0)
                if idx not in calls:
                    calls[idx] = {"id": "", "name": "", "args": []}
                entry = calls[idx]
                if tc.get("id"):
                    entry["id"] = tc["id"]
                fn = tc.get("function") or {}
                if fn.get("name"):
                    entry["name"] = fn["name"]
                if fn.get("arguments"):
                    entry["args"].append(fn["arguments"])

    tool_calls = []
    for idx in sorted(calls):
        entry = calls[idx]
        text = "".join(entry["args"]).strip()
        if not text:
            args = {}
        else:
            try:
                args = json.loads(text)
            except (ValueError, TypeError):
                parse_error = "arguments JSON invalides"
                continue  # tool_calls vide pour cet appel (spec)
            if not isinstance(args, dict):
                parse_error = "arguments JSON invalides"
                continue
        tool_calls.append({"id": entry["id"], "name": entry["name"],
                           "arguments": args})

    return {"content": "".join(content_parts),
            "reasoning": "".join(reasoning_parts),
            "tool_calls": tool_calls,
            "finish_reason": finish_reason or "stop",
            "usage": usage,
            "timings": timings,
            "parse_error": parse_error}
