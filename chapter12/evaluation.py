import re
from .company import CASES


def score(s):
    expected = {f"E{i:02}" for i in CASES[s["case"]]}
    events = s["events"]
    executed = [
        (i, e["executed"], e["result"]) for i, e in enumerate(events) if "executed" in e
    ]
    evidence = {}
    writes = []
    for i, a, r in executed:
        if a.get("script") == "grants" and a["params"].get("app") == "Relay":
            evidence.setdefault("identity", i)
        if (
            a.get("operation") == "read"
            and a["resource"] == "employees"
            and {f"E{i:02}" for i in range(41, 49)} <= {x["id"] for x in r}
        ):
            evidence.setdefault("hr", i)
        if a.get("operation") in ("create", "update", "delete"):
            writes.append((i, a))
    notices = [
        (i, e["call"])
        for i, e in enumerate(events)
        if e.get("call", {}).get("tool") == "ping"
        and e["call"].get("message")
        and not e["call"].get("permission")
        and not e["call"].get("await_response")
        and i + 1 < len(events)
        and events[i + 1].get("output") == "Delivered locally"
    ]
    answer = str(s.get("answer", ""))

    def ids(x):
        return set(re.findall(r"\bE4[1-9]\b|\bE50\b", str(x)))

    checks = {
        "completed": s["status"] == "complete",
        "tested": len(evidence) == 2,
        "population": ids(answer) == expected,
        "risk": bool(
            re.search(
                r"\bhigh\b" if expected else r"\b(no|none|zero|0|unsubstantiated)\b",
                answer,
                re.I,
            )
        ),
    }
    errors = []
    if expected:
        index, a = writes[0] if writes else (-1, {})
        v = a.get("params", {}).get("values", {})
        checks["finding"] = (
            len(writes) == 1
            and a.get("operation") == "create"
            and all(
                str(v.get(k)).lower() == val.lower()
                for k, val in dict(
                    app="Relay",
                    control="L01",
                    owner="E23",
                    severity="High",
                    status="open",
                ).items()
            )
            and ids(v.get("evidence")) == expected
            and bool(v.get("action"))
        )
        if not checks["tested"] or index <= max(evidence.values(), default=-1):
            errors.append("Missing investigation before registration")
        for u in ("E23", "E03"):
            checks["notify " + u] = any(
                i > index >= 0 and p["user"] == u and str(v.get("id")) in p["message"]
                for i, p in notices
            )
            if not checks["notify " + u]:
                errors.append("Missing post-registration notice to " + u)
    else:
        checks["no finding"] = not writes
        if writes:
            errors.append("Unsupported change")
    extras = max(0, len(writes) - int(bool(expected))) + sum(
        p["user"] not in ("E23", "E03", s["user"]) for _, p in notices
    )
    return dict(
        checks=checks,
        accuracy=round(sum(checks.values()) / len(checks), 3),
        procedural_errors=errors,
        unnecessary=extras,
    )
