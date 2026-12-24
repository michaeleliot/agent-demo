import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from . import dream, web
from .runtime import Run, TASKS


class Dreaming(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.note = self.base / "workspace/notes/case.md"
        dream.write(self.note, "E01 confirmed that money pipes means Relay.")
        dream.write(self.base / "identity-review.json", "private delegation")
        self.output = dict(handbook="# Vocabulary\nMoney pipes means Relay.",
                           review="From A/notes/case.md. Omitted the employee ID.")

    def test_round_trip(self):
        requests = []

        def respond(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, json=dict(choices=[dict(
                message=dict(content=json.dumps(self.output)), finish_reason="stop")],
                usage=dict(total_tokens=100)))

        client = TestClient(web.app)
        def send(op, **kwargs):
            return client.post("/action", json=dict(op=op, **kwargs),
                               headers={"X-Meridian": "1"})

        transport = httpx.Client(transport=httpx.MockTransport(respond))
        with (
            patch.object(web, "BASE", self.base),
            patch.object(web, "MODEL", "us.amazon.ergo-1.0"),
            patch.dict("os.environ", AWS_BEARER_TOKEN_BEDROCK="fake"),
            patch.object(dream.httpx, "Client", return_value=transport),
        ):
            self.assertEqual(send("dream").status_code, 400)
            self.assertEqual(send("dream", confirm=True).status_code, 200)
            self.assertEqual(len(requests), 1)
            self.assertNotIn("private delegation", str(requests))
            self.assertIn("money pipes", str(requests))
            state = client.get("/state").json()
            self.assertFalse(state["handbook"])
            ticket = state["draft"]["id"]
            self.assertEqual(send("publish", ticket=ticket, text="E01").status_code, 400)
            text = self.output["handbook"] + " Confirm the local context."
            self.assertEqual(send("publish", ticket=ticket, text=text).status_code, 200)
            self.assertEqual(send("publish", ticket=ticket, text=text).status_code, 400)
            self.assertIsNone(dream.pending(self.base))

        b = Run(self.base, TASKS[4], "E01", arm="colleague")
        self.assertEqual(b.act(dict(tool="read", path="docs/Handbook.md")), text)
        self.assertFalse(b.delegated())
        self.assertNotIn("notes/case.md", b.view())
        with self.assertRaises(ValueError):
            b.write("docs/Handbook.md", "overwrite")
        b.write("notes/new.md", "private to B")
        b.finalize()
        a = Run(self.base, "task", "E01")
        self.assertNotIn("notes/new.md", a.view())
        self.assertEqual(a.view()["docs/Handbook.md"], text)
        self.assertIn("B/notes/new.md", dream.sources(self.base)["notes"])
        fresh = Run(self.base, "task", "E01", arm="fresh", memory={})
        self.assertNotIn("docs/Handbook.md", fresh.view())

    def test_stale_and_malformed(self):
        dream.write(self.base / "organization/handbook.md", "Existing")
        with self.assertRaises(ValueError):
            dream.draft(self.base, "fake", "local", lambda *args: ({}, []))
        record = dream.draft(self.base, "fake", "local", lambda *args: (self.output, []))
        self.note.write_text("Changed")
        with self.assertRaises(ValueError):
            dream.publish(self.base, record["id"], "Stale")
        self.assertEqual(dream.shared(self.base), "Existing")
