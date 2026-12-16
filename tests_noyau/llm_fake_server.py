"""Faux serveur llama.cpp pour les tests de hm/llm.py (non découverts par
unittest : ce n'est pas un fichier test_*). http.server sur 127.0.0.1, port
libre, thread : /props, /v1/models, /tokenize et flux SSE scripté pour
/v1/chat/completions. Aucun appel au vrai serveur."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Etat partagé du faux serveur (scripté par chaque test)
state = {"props": {"model_path": "qwen4-35b", "n_ctx": 32768, "n_slots": 1},
         "script": [], "status": 200, "tokenize_ok": True, "last_payload": None,
         "avant_entetes": 0}     # secondes de silence AVANT les en-têtes (lecture du prompt)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _json(self, obj, status=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/props":
            self._json(state["props"])
        elif self.path == "/v1/models":
            self._json({"data": state.get("models_data", [{"id": "qwen4-35b"}])})
        else:
            self.send_error(404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            payload = {}
        if self.path == "/tokenize":
            if not state["tokenize_ok"]:
                self.send_error(500)
                return
            self._json({"tokens": list(range(len(payload.get("content", "")) // 4))})
        elif self.path == "/v1/chat/completions":
            state["last_payload"] = payload
            if state["status"] != 200:
                self.send_error(state["status"])
                return
            if state["avant_entetes"]:
                time.sleep(float(state["avant_entetes"]))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            try:
                for line in state["script"]:
                    # entrée de temporisation {"sleep": n} : serveur muet n s
                    if isinstance(line, dict) and "sleep" in line and "choices" not in line:
                        time.sleep(float(line["sleep"]))
                        continue
                    txt = "data: " + json.dumps(line, ensure_ascii=False) + "\n\n"
                    self.wfile.write(txt.encode("utf-8"))
                    self.wfile.flush()
                self.wfile.write(b"data: [DONE]\n\n")
            except (ConnectionError, OSError):
                pass  # client a coupé (stop_event) : bruit attendu
        else:
            self.send_error(404)


_server = None
_thread = None


def start_server():
    """Démarre le faux serveur sur un port libre de 127.0.0.1 ; retourne l'URL."""
    global _server, _thread
    _server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    _thread = threading.Thread(target=_server.serve_forever, daemon=True)
    _thread.start()
    return "http://127.0.0.1:%d" % _server.server_address[1]


def stop_server():
    global _server, _thread
    if _server is not None:
        _server.shutdown()
        _server.server_close()
        _server = None
        _thread = None


def chunk(content=None, reasoning=None, tool_calls=None, finish=None):
    """Construit un chunk SSE standard (delta + usage + timings)."""
    delta = {}
    if content is not None:
        delta["content"] = content
    if reasoning is not None:
        delta["reasoning_content"] = reasoning
    if tool_calls is not None:
        delta["tool_calls"] = tool_calls
    return {"choices": [{"delta": delta, "finish_reason": finish}],
            "usage": {"completion_tokens": 5},
            "timings": {"predicted_per_second": 12.5}}