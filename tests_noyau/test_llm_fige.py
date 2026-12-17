"""Flux figé : le serveur envoie le début d'une réponse puis plus rien.
Le client doit rendre la main (LlamaError) au lieu d'attendre le timeout de 30 min."""
import http.server
import threading
import time
import unittest

from noyau.llm import LlamaClient, LlamaError


class _Fige(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/slots":
            corps = b'[{"id":0,"is_processing":true,"next_token":[{"n_decoded":42}]}]'
            self.send_response(200)
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(b'data: {"choices":[{"delta":{"content":"bon"}}]}\n\n')
        self.wfile.flush()
        time.sleep(self.server.pause)             # plus rien, mais la connexion reste ouverte


def _serveur(pause):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Fige)
    srv.daemon_threads = True
    srv.pause = pause
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class TestFlux(unittest.TestCase):
    def test_flux_fige_coupe_avec_diagnostic(self):
        srv = _serveur(30)
        self.addCleanup(srv.shutdown)
        c = LlamaClient(f"http://127.0.0.1:{srv.server_port}", timeout=60, silence_flux=1)
        t0 = time.time()
        with self.assertRaises(LlamaError) as cm:
            c.chat([{"role": "user", "content": "x"}])
        self.assertLess(time.time() - t0, 10)
        self.assertIn("flux figé", str(cm.exception))
        self.assertIn("#0 occupé (42 jetons produits)", str(cm.exception))

    def test_flux_normal_non_coupe(self):
        srv = _serveur(0.3)                       # silence plus court que le seuil : pas d'erreur
        self.addCleanup(srv.shutdown)
        c = LlamaClient(f"http://127.0.0.1:{srv.server_port}", timeout=60, silence_flux=5)
        self.assertEqual(c.chat([{"role": "user", "content": "x"}]).content, "bon")

    def test_stop_reste_entendu_pendant_le_silence(self):
        srv = _serveur(30)
        self.addCleanup(srv.shutdown)
        c = LlamaClient(f"http://127.0.0.1:{srv.server_port}", timeout=60, silence_flux=120)
        stop = threading.Event()
        threading.Timer(0.5, stop.set).start()
        t0 = time.time()
        r = c.chat([{"role": "user", "content": "x"}], stop_event=stop)
        self.assertEqual(r.finish_reason, "interrupted")
        self.assertLess(time.time() - t0, 5)


if __name__ == "__main__":
    unittest.main()
