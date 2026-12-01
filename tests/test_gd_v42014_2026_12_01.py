"""v4.20.14 (Chase t1789u): medium reasoning on the main GD answer only; payload is actually sent."""
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gd_llm
import gd_turn


class _Resp:
    def __init__(self, sink):
        self.sink = sink

    def create(self, **k):
        self.sink.clear()
        self.sink.update(k)
        return {"output": [], "usage": {}}


class _Chat:
    def __init__(self, sink):
        self.sink = sink

    def create(self, **k):
        self.sink.clear()
        self.sink.update(k)
        class M:
            content = "ok"
        class C:
            message = M()
        class R:
            choices = [C()]
            usage = None
        return R()


class _Client:
    def __init__(self, resp_sink, chat_sink=None):
        self.responses = _Resp(resp_sink)
        self.chat = type("Ch", (), {"completions": _Chat(chat_sink if chat_sink is not None else {})})()


class TestMediumReasoningOnMainAnswer(unittest.TestCase):
    def test_constant_is_medium(self):
        self.assertEqual(gd_llm.GD_ASK_REASONING_EFFORT, "medium")
        self.assertEqual(gd_llm.GD_RESPOND_TEMPERATURE, 0.7)

    def test_startup_reports_medium(self):
        f = gd_turn.startup_fields("v4.20.14", "deadbeef")
        self.assertEqual(f["reasoning_effort"], "medium")

    def _respond(self, **kw):
        seen = {}
        gd_llm.respond(
            [],
            [],
            secret_fn=lambda n: "k" if n == "XAI_API_KEY" else None,
            client_factory=lambda *a, **k: _Client(seen),
            **kw,
        )
        return seen

    def test_respond_sends_medium_in_the_request_payload(self):
        seen = self._respond()
        self.assertEqual(seen["temperature"], 0.7)
        self.assertIn("extra_body", seen)
        self.assertEqual(seen["extra_body"].get("reasoning_effort"), "medium")
        self.assertNotIn("prompt_cache_key", seen["extra_body"])

    def test_respond_merges_reasoning_with_the_cache_key(self):
        seen = self._respond(cache_key="abc")
        self.assertEqual(seen["extra_body"], {"reasoning_effort": "medium", "prompt_cache_key": "abc"})

    def test_complete_chat_does_not_set_reasoning_by_default(self):
        """Story / plate path: complete_chat stays unset unless a caller passes reasoning_effort."""
        src = (ROOT / "gd_llm.py").read_text(encoding="utf-8")
        # The default argument on complete_chat is still None, and story/plate do not pass it.
        self.assertIn("reasoning_effort: str | None = None", src)
        story = (ROOT / "gd_story.py").read_text(encoding="utf-8")
        plate = (ROOT / "gd_picture.py").read_text(encoding="utf-8")
        self.assertNotIn("reasoning_effort", story)
        self.assertNotIn("reasoning_effort", plate)
        seen = {}

        def factory(provider, **k):
            return _Client({}, seen)

        # complete_chat walks providers; give it a working xAI client and key.
        out = gd_llm.complete_chat(
            [{"role": "user", "content": "hi"}],
            secret_fn=lambda n: "k" if n in ("XAI_API_KEY", "GROQ_API_KEY") else None,
            client_factory=factory,
            providers=["xai"],
        )
        self.assertEqual(out, "ok")
        self.assertNotIn("extra_body", seen)


if __name__ == "__main__":
    unittest.main()
