"""Aides pour les tests de l'agent (non collectées par unittest)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from noyau.policy import Policy          # noqa: E402
from noyau.audit import Audit            # noqa: E402
from noyau.fileops import FileOps        # noqa: E402
from noyau.context import ContextManager # noqa: E402
from noyau.agent import Agent            # noqa: E402
from noyau.llm import Reply              # noqa: E402
import fixtures                       # noqa: E402


class FakeClient:
    """Rejoue une liste de Reply ; enregistre les appels reçus.
    Une Exception dans la liste est levée par chat()."""

    def __init__(self, replies=None):
        self.replies = list(replies or [])
        self.calls = []

    def chat(self, messages, tools=None, max_tokens=2048,
             reasoning_effort="low", stop_event=None, **kw):
        self.calls.append({"messages": messages, "tools": tools})
        if stop_event is not None and stop_event.is_set():
            return Reply(content="", finish_reason="interrupted")
        if not self.replies:
            raise AssertionError("FakeClient : plus de Reply scriptées")
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def call(name, args, cid="c1"):
    """Un tool_call au format attendu par l'agent."""
    return {"id": cid, "name": name, "arguments": args}


def deny(kind, title, detail):
    return False


def make(replies, mode="code", n_ctx=100000, reserve=2048, **agent_kw):
    """Construit (agent, ctx, fo) dans un workspace de test jetable."""
    ws = fixtures.new_dir("ws")
    hn = fixtures.new_dir("hn")
    pol = Policy([(ws, "rw")], hn, workspace=ws)
    audit = Audit(os.path.join(hn, "state", "audit.jsonl"))
    fo = FileOps(pol, deny, audit, os.path.join(hn, "state"), ws)
    ctx = ContextManager(n_ctx, lambda t: max(1, len(t) // 4),
                         reserve_response=reserve)
    agent = Agent(FakeClient(replies), fo, ctx, mode=mode, **agent_kw)
    return agent, ctx, fo