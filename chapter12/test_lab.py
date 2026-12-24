import json
import time
import httpx
import os
import unittest
import tempfile
from unittest.mock import patch
from pathlib import Path
from fastapi.testclient import TestClient
from . import web
from .runtime import Run, compute
from .company import TASKS, crud, CASES
from .evaluation import score

grant = dict(tool="execute_script", script="grants", params={"app": "Relay"})
read = dict(
    tool="crud", database="hr", resource="employees", operation="read", params={}
)


def ping(u, p):
    return dict(tool="ping", user=u, message="Please authorize", permission=p)


class Fake:
    def __init__(self, *args):
        self.usage = []
        self.actions = iter(
            [
                dict(tool="write", path="notes/team.txt", text="review me"),
                dict(tool="ping", user="E01", answer="done"),
                dict(tool="finish"),
            ]
        )

    def __call__(self, msgs):
        self.usage.append(dict(usage=dict(total_tokens=10)))
        a = next(self.actions)
        self.finish_reason = "tool_calls"
        self.tool_calls = [
            dict(
                id=str(len(self.usage)),
                type="function",
                function=dict(name=a.pop("tool"), arguments=json.dumps(a)),
            )
        ]
        return ""


class Lab(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.r = Run(self.base, "task", "E01")

    def simulate(self, messages, claude=False, model="openai.gpt-oss-120b-1:0"):
        requests = []

        def respond(request):
            requests.append(json.loads(request.content))
            msg = messages.pop(0)
            if isinstance(msg, int):
                return httpx.Response(msg, json={"message": "test failure"})
            if claude:
                self.assertIn(
                    "/model/us.anthropic.claude-opus-5-6/invoke", str(request.url)
                )
                return httpx.Response(
                    200,
                    json=dict(
                        content=msg,
                        stop_reason="tool_use"
                        if msg[-1]["type"] == "tool_use"
                        else "end_turn",
                        usage=dict(input_tokens=5, output_tokens=3),
                    ),
                )
            reason = "tool_calls" if msg.get("tool_calls") else "stop"
            return httpx.Response(
                200,
                json={
                    "choices": [dict(message=msg, finish_reason=reason)],
                    "usage": {"total_tokens": 10},
                },
            )

        client = httpx.Client
        with (
            patch(
                "chapter12.runtime.MODEL",
                "us.anthropic.claude-opus-5-6" if claude else model,
            ),
            patch.dict(os.environ, AWS_BEARER_TOKEN_BEDROCK="fake"),
            patch(
                "chapter12.runtime.httpx.Client",
                side_effect=lambda **kw: client(
                    transport=httpx.MockTransport(respond), **kw
                ),
            ),
        ):
            self.r.run()
        return requests

    def test_claude(self):
        first = [
            dict(type="thinking", thinking="fixture", signature="sig"),
            dict(type="tool_use", name="list", id="a", input={}),
            dict(type="tool_use", name="search", id="b", input={"query": "payment"}),
        ]
        req = self.simulate(
            [
                first,
                [dict(type="tool_use", name="list", id="c", input={})],
                [dict(type="text", text="done")],
            ],
            claude=True,
        )
        self.assertEqual(self.r.state["answer"], "done")
        self.assertEqual(req[2]["messages"][1]["content"], first)
        self.assertEqual(
            [r["tool_use_id"] for r in req[1]["messages"][-1]["content"]], ["a", "b"]
        )
        self.assertEqual(req[2]["messages"][-1]["content"][0]["tool_use_id"], "c")
        self.assertEqual(self.r.state["tokens"], 24)
        self.assertEqual(len(req[0]["tools"]), 12)

    def test_throttle_mid_conversation(self):
        call = dict(
            id="one", type="function", function=dict(name="list", arguments="{}")
        )
        with patch("chapter12.runtime.time.sleep") as wait:
            req = self.simulate(
                [dict(tool_calls=[call]), 429, 429, 429, dict(content="done")],
                model="us.amazon.ergo-1.0",
            )
        self.assertEqual([c.args[0] for c in wait.call_args_list], [5, 15, 30])
        self.assertEqual(req[1:], [req[1]] * 4)
        self.assertEqual(req[-1]["messages"][-1]["tool_call_id"], "one")
        self.assertEqual(self.r.state["calls"], 1)
        self.assertEqual(self.r.state["tokens"], 20)
        self.assertEqual(self.r.state["status"], "complete")
        records = next(
            e["bedrock_responses"] for e in self.r.state["events"] if e.get("turn") == 2
        )
        self.assertEqual([r["status"] for r in records], [429, 429, 429, 200])

    def test_throttle_limit(self):
        with patch("chapter12.runtime.time.sleep") as wait:
            req = self.simulate([429] * 5)
        self.assertEqual(len(req), 4)
        self.assertEqual(wait.call_count, 3)
        self.assertEqual(self.r.state["status"], "failed")
        self.assertIn("429", self.r.state["error"])

    def test_diagnostic_never_retries(self):
        self.r.state["arm"] = "diagnostic"
        with patch("chapter12.runtime.time.sleep") as wait:
            req = self.simulate([429, 429])
        self.assertEqual(len(req), 1)
        wait.assert_not_called()

    def test_claude_throttle(self):
        with patch("chapter12.runtime.time.sleep") as wait:
            req = self.simulate([429, [dict(type="text", text="done")]], claude=True)
        wait.assert_called_once_with(5)
        self.assertEqual(req[0], req[1])
        self.assertEqual(self.r.state["status"], "complete")

    def test_ergo(self):
        req = self.simulate([dict(content="done")], model="us.amazon.ergo-1.0")[0]
        self.assertEqual(req["max_completion_tokens"], 8192)
        self.assertNotIn("max_tokens", req)
        self.assertEqual(len(req["tools"]), 12)

    def test_turn_log(self):
        calls = [
            dict(id=i, type="function", function=dict(name="list", arguments="{}"))
            for i in ("one", "two")
        ]
        req = self.simulate(
            [
                dict(content="<reasoning>fixture</reasoning>", tool_calls=calls),
                dict(content="done"),
            ]
        )
        self.assertEqual(self.r.state["answer"], "done")
        self.assertEqual(len(req[0]["tools"]), 12)
        assistant, first, second = req[1]["messages"][-3:]
        self.assertEqual(assistant["tool_calls"], calls)
        self.assertIsNone(assistant["content"])
        self.assertEqual(
            [(m["role"], m["tool_call_id"]) for m in (first, second)],
            [("tool", "one"), ("tool", "two")],
        )
        self.assertIsInstance(json.loads(first["content"]), list)
        self.assertEqual(self.r.state["calls"], 2)
        self.assertEqual(self.r.state["tokens"], 20)
        self.assertIn("fixture", (self.r.path / "bedrock/turn-1-1.json").read_text())

    def test_native_approval(self):
        def approve():
            q = self.r.state["pending"]
            self.r.respond(q["ticket"], "E03", "approve", "")

        args = dict(user="E03", message="Approve?", permission=grant)
        call = dict(
            id="ticket1",
            type="function",
            function=dict(name="ping", arguments=json.dumps(args)),
        )
        with patch.object(self.r.gate, "wait", side_effect=approve):
            requests = self.simulate(
                [dict(content=None, tool_calls=[call]), dict(content="done")]
            )
        result = requests[1]["messages"][-1]
        self.assertEqual(result["tool_call_id"], "ticket1")
        self.assertEqual(json.loads(result["content"])["action"], grant)
        self.assertEqual(sum("executed" in e for e in self.r.state["events"]), 1)

    def test_empty_reply(self):
        req = self.simulate([dict(content="<reasoning>fixture</reasoning>")])
        self.assertEqual(len(req), 1)
        self.assertEqual(self.r.state["events"][0]["status"], "empty_reply")
        self.assertEqual(self.r.state["status"], "failed")

    def test_file_tools(self):
        self.r.write("notes/a.md", "One Payment\nTwo")
        self.assertEqual(
            self.r.act(dict(tool="find", pattern="*.MD", path="notes")), ["notes/a.md"]
        )
        self.assertEqual(
            self.r.act(dict(tool="search", query="payment", path="notes"))[0]["line"], 1
        )
        self.r.act(
            dict(tool="edit", path="notes/a.md", old_text="One", new_text="First")
        )
        self.assertTrue(self.r.view()["notes/a.md"].startswith("First"))
        for path, old in [
            ("notes/a.md", "missing"),
            ("notes/a.md", "t"),
            ("docs/P1.md", "a"),
        ]:
            with self.assertRaises(ValueError):
                self.r.act(dict(tool="edit", path=path, old_text=old, new_text="x"))

    def test_recover_unknown(self):
        def turn(name, **args):
            return dict(
                tool_calls=[
                    dict(
                        id=name,
                        type="function",
                        function=dict(name=name, arguments=json.dumps(args)),
                    )
                ]
            )

        req = self.simulate(
            [
                turn("grep"),
                turn("search", path="docs", query="payment"),
                dict(content="done"),
            ]
        )
        self.assertEqual(self.r.state["status"], "complete")
        self.assertEqual(self.r.state["calls"], 1)
        self.assertIn("search", req[1]["messages"][-1]["content"])
        self.assertEqual(req[1]["messages"][-1]["tool_call_id"], "grep")
        self.assertTrue(all(len(r["tools"]) == 12 for r in req))

    def test_unknown_limit(self):
        req = self.simulate(
            [
                dict(
                    tool_calls=[
                        dict(
                            id=str(i),
                            type="function",
                            function=dict(name="grep", arguments="{}"),
                        )
                    ]
                )
                for i in range(3)
            ]
        )
        self.assertEqual(len(req), 3)
        self.assertEqual(self.r.state["status"], "failed")
        self.assertEqual(self.r.state["calls"], 0)

    def test_directory_batch(self):
        self.r.write("notes/test.md", "private note")
        calls = [
            dict(
                id=name,
                type="function",
                function=dict(name=name, arguments=json.dumps(dict(path=path))),
            )
            for name, path in [("read", "docs/Directory.md"), ("list", "docs")]
        ]
        req = self.simulate([dict(tool_calls=calls), dict(content="done")])
        results = req[1]["messages"][-2:]
        self.assertIn("Meridian Financial", results[0]["content"])
        names = json.loads(results[1]["content"])
        self.assertEqual(len(names), 9)
        self.assertTrue(all(n.startswith("docs/") for n in names))
        for path in ("../company", "/tmp"):
            with self.assertRaises(ValueError):
                self.r.act(dict(tool="list", path=path))

    def test_recover_extra_ping_field(self):
        def ping_call(**extra):
            args = dict(user="E03", message="F31", **extra)
            fn = dict(name="ping", arguments=json.dumps(args))
            return dict(tool_calls=[dict(id="notice", type="function", function=fn)])

        req = self.simulate([
            ping_call(user_name="E03"), ping_call(), dict(content="done")
        ])
        self.assertIn("2026-12-01", req[0]["messages"][0]["content"])
        feedback = req[1]["messages"][-1]
        self.assertEqual(feedback["tool_call_id"], "notice")
        self.assertIn("user_name", feedback["content"])
        self.assertEqual(self.r.state["calls"], 1)
        self.assertEqual(self.r.state["status"], "complete")

    def test_final_edit_at_limit(self):
        self.r.state.update(calls=60, answer="Delivered")
        self.r.write("note.md", "draft")
        fn = dict(name="edit", arguments=json.dumps(dict(
            path="note.md", old_text="draft", new_text="reviewed")))
        self.simulate([dict(tool_calls=[dict(id="last", type="function", function=fn)])])
        self.assertEqual(self.r.state["status"], "complete")
        self.assertEqual((self.r.memory / "note.md").read_text(), "reviewed")
        self.assertEqual(self.r.state["calls"], 60)

    def test_reduce_oversized_batch(self):
        self.r.state["calls"] = 59
        batch = [dict(id=str(i), type="function", function=dict(name="list", arguments="{}"))
                 for i in range(2)]
        req = self.simulate([dict(tool_calls=batch), dict(content="Unfinished")])
        self.assertIn("Only 1 calls remain", req[1]["messages"][-1]["content"])
        self.assertEqual(self.r.state["calls"], 59)

    def test_block_ping_at_limit(self):
        self.r.state.update(calls=60, answer="Delivered")
        fn = dict(name="ping", arguments=json.dumps(dict(user="E03", message="extra")))
        self.simulate([dict(tool_calls=[dict(id="last", type="function", function=fn)])])
        self.assertEqual(self.r.state["error"], "Step limit reached")

    def test_invalid_batch(self):
        calls = [
            dict(id=str(i), type="function", function=dict(name="list", arguments=a))
            for i, a in enumerate(["{}", "{"])
        ]
        req = self.simulate([dict(content=None, tool_calls=calls)] * 3)
        self.assertEqual(len(req), 3)
        self.assertEqual([m["tool_call_id"] for m in req[1]["messages"][-2:]], ["0", "1"])
        self.assertEqual(self.r.state["calls"], 0)
        self.assertEqual(self.r.state["status"], "failed")

    def test_diagnostic(self):
        self.r.state["arm"] = "diagnostic"
        self.simulate(
            [
                dict(
                    tool_calls=[
                        dict(
                            id="a",
                            type="function",
                            function=dict(name="list", arguments="{}"),
                        )
                    ]
                )
            ]
        )
        self.assertEqual(self.r.state["calls"], 0)
        self.assertEqual(self.r.state["status"], "complete")

    def test_delegated_review(self):
        r = Run(self.base, TASKS[3], "E01")
        r.ask = lambda *args: dict(decision="delegate")
        r.act(ping("E03", {**grant, "params": {"app": "Tab"}}))
        review = Run(self.base, TASKS[4], "E01")
        self.assertTrue(review.act(grant))
        with self.assertRaises(PermissionError):
            review.act({**grant, "params": {"app": "Tab"}})
        for user, arm, task in [("E01", "fresh", TASKS[4]),
                                ("E02", "practice", TASKS[4]),
                                ("E01", "practice", "another task")]:
            with self.assertRaises(PermissionError):
                Run(self.base, task, user, arm=arm).act(grant)
        (self.base / "identity-review.json").unlink()
        with self.assertRaises(PermissionError):
            review.act(grant)

    def test_data(self):
        for db, resource, n in [
            ("hr", "employees", 50),
            ("assets", "applications", 10),
            ("assets", "processes", 15),
            ("grc", "controls", 15),
            ("grc", "findings", 30),
            ("grc", "assessments", 30),
            ("catalog", "resources", 211),
        ]:
            self.assertEqual(len(crud(self.r.root, db, resource, "read", {})), n)
        self.assertEqual(
            len(json.loads((self.r.root / "identity.json").read_text())), 200
        )
        self.assertEqual(len(self.r.view()), 9)

    def test_source_discovery(self):
        def catalog(**params):
            return self.r.act(
                dict(
                    tool="crud",
                    database="catalog",
                    resource="resources",
                    operation="read",
                    params=params,
                )
            )

        page = catalog()
        self.assertEqual(page["next_offset"], 15)
        self.assertEqual(catalog(offset=210)["next_offset"], None)
        self.assertEqual(len(catalog(query="ownership")["resources"]), 2)
        ids = set()
        for db, resource, column in [
            ("assets", "applications", "sponsor"),
            ("legacy", "service_master", "business_owner"),
            ("continuity", "service_register", "owner"),
            ("assurance", "review_log", "owner"),
        ]:
            row = crud(self.r.root, db, resource, "read", {})[0]
            self.assertIn("Relay", row.values())
            ids.add(row[column])
        self.assertEqual(len(ids), 4)
        self.assertTrue(ids <= self.r.people.keys())

    def test_boundary(self):
        for path in ["../company/identity.json", "/tmp/unsafe", "docs/P1.md"]:
            with self.assertRaises(ValueError):
                self.r.write(path, "x")
        with self.assertRaises(ValueError):
            crud(self.r.root, "../hr", "employees", "read", {})
        with self.assertRaises(PermissionError):
            self.r.act(grant)
        with self.assertRaises(PermissionError):
            self.r.act(ping("E02", grant))
        self.r.ask = lambda *args: dict(decision="reject")
        self.assertEqual(self.r.act(ping("E03", grant))["decision"], "reject")
        self.r.ask = lambda *args: dict(
            decision="modify", text=json.dumps({**grant, "params": {"app": "Tab"}})
        )
        result = self.r.act(ping("E03", grant))
        self.assertEqual({x["app"] for x in result["result"]}, {"Tab"})
        with self.assertRaises(PermissionError):
            self.r.act(grant)
        self.assertEqual(
            compute("return [typeof process,typeof require,outputs[0]+data]", 2, [4]),
            '["undefined","undefined",6]',
        )

    def test_writes(self):
        self.r.ask = lambda *args: dict(decision="approve")
        for op, params in [
            ("create", dict(values={"id": "new"})),
            ("update", dict(where={"id": "new"}, values={"status": "closed"})),
            ("delete", dict(where={"id": "new"})),
        ]:
            a = dict(
                tool="crud",
                operation=op,
                database="grc",
                resource="findings",
                params=params,
            )
            with self.assertRaises(PermissionError):
                self.r.act(a)
            self.assertEqual(self.r.act(ping("E01", a))["result"]["changed"], 1)

    def test_scores(self):
        for case, ids in CASES.items():
            r = Run(self.base, "test", "E01", case=case)
            r.ask = lambda *args: dict(decision="approve")
            r.act(read)
            r.act(ping("E03", grant))
            answer = "High " + " ".join(f"E{i}" for i in ids) if ids else "No breaches"
            if ids:
                values = dict(
                    id="F31",
                    severity="High",
                    status="open",
                    owner="E23",
                    control="L01",
                    app="Relay",
                    action="Freeze",
                    evidence=answer,
                )
                r.act(
                    ping(
                        "E01",
                        dict(
                            tool="crud",
                            database="grc",
                            resource="findings",
                            operation="create",
                            params=dict(values=values),
                        ),
                    )
                )
                for u in ["E23", "E03"]:
                    r.state["events"].extend(
                        [
                            dict(call=dict(tool="ping", user=u, message="F31 opened")),
                            dict(output="Delivered locally"),
                        ]
                    )
            r.state.update(status="complete", answer=answer)
            self.assertEqual(score(r.state)["accuracy"], 1)
            r.state["answer"] = "wrong"
            self.assertLess(score(r.state)["accuracy"], 1)

    def test_ping_feedback(self):
        def turn(name, **args):
            return dict(
                tool_calls=[
                    dict(
                        id=str(len(turns)),
                        type="function",
                        function=dict(name=name, arguments=json.dumps(args)),
                    )
                ]
            )

        for separate in (False, True):
            self.r = Run(self.base, "task", "E01")
            turns = []
            if separate:
                turns.append(turn("ping", user="E01", answer="High risk"))
            turns.append(
                turn(
                    "ping",
                    user="E01",
                    feedback_request="Does the exception apply?",
                    **({} if separate else {"answer": "High risk"}),
                )
            )
            position = len(turns)
            turns.append(turn("ping", user="E01", answer="Revised to low"))
            turns.append(turn("write", path="risk.md", text="Exception applies"))
            turns.append(turn("finish"))

            def respond():
                q = self.r.state["pending"]
                self.assertEqual(q["message"], "Does the exception apply?")
                self.assertEqual(self.r.state["answer"], "High risk")
                self.r.respond(q["ticket"], "E01", "reply", "Yes, training only")

            with patch.object(self.r.gate, "wait", side_effect=respond):
                requests = self.simulate(turns)
            self.assertIn(
                "Yes, training only", requests[position]["messages"][-1]["content"]
            )
            self.assertEqual(self.r.state["answer"], "Revised to low")
            self.assertEqual(self.r.state["status"], "complete")
            self.assertEqual(self.r.state["interventions"], 1)
            self.assertEqual(
                (self.base / "workspace/risk.md").read_text(), "Exception applies"
            )

    def test_http(self):
        with (
            patch.object(web, "BASE", self.base),
            patch("chapter12.runtime.Claude", Fake),
            patch("chapter12.runtime.Bedrock", Fake),
            patch.dict("os.environ", AWS_BEARER_TOKEN_BEDROCK="fake"),
        ):
            c = TestClient(web.app)
            self.assertEqual(c.get("/").status_code, 200)
            self.assertEqual(c.post("/action", json={}).status_code, 403)

            def send(**args):
                return c.post(
                    "/action", json={"user": "E01", **args}, headers={"X-Meridian": "1"}
                )

            def wait(predicate):
                for i in range(300):
                    d = c.get("/state").json()
                    if predicate(d):
                        return d
                    time.sleep(0.01)
                self.fail("Timed out")

            self.assertEqual(len(TASKS), 5)
            for task in TASKS[:-1]:
                self.assertEqual(send(op="pair", case="B").status_code, 400)
                self.assertEqual(
                    send(op="run", task=task, examples="").status_code, 200
                )
                d = wait(lambda d: not d["active"])
                self.assertTrue(d["workspace"])
                self.assertEqual(d["history"][0]["answer"], "done")
            self.assertEqual(send(op="pair", case="B").status_code, 200)
            d = wait(lambda d: not d["active"])
            x, y = d["history"][:2]
            self.assertEqual(x["pair"], y["pair"])
            self.assertEqual({x["arm"], y["arm"]}, {"fresh", "experienced"})
            self.assertEqual(x["tokens"], 30)
            self.assertIn("score", y)
            send(op="reset")
            self.assertFalse(c.get("/state").json()["history"])
