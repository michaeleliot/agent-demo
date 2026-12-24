"""Bedrock InvokeModel adapter for one Meridian conversation."""

import json
from urllib.parse import quote


class Claude:
    def __init__(self, client, model, key, region):
        self.client = client
        self.url = f"https://bedrock-runtime.{region}.amazonaws.com/model/{quote(model, safe='')}/invoke"
        self.key = key
        self.usage = []
        self.history = []
        self.cursor = 0

    def __call__(self, messages):
        if not self.history:
            self.history.append(messages[1])
        else:
            # Replay the original signed assistant blocks unchanged. Group all
            # results from the previous assistant turn in one user message.
            results = []
            for msg in messages[self.cursor + 1 :]:
                result = json.loads(msg["content"])
                results.append(
                    dict(
                        type="tool_result",
                        tool_use_id=msg["tool_call_id"],
                        content=msg["content"],
                        is_error=isinstance(result, dict) and "error" in result,
                    )
                )
            self.history.append(dict(role="user", content=results))
        self.cursor = len(messages)
        tools = [
            dict(
                name=f["name"],
                description=f["description"],
                input_schema=f["parameters"],
            )
            for f in (t["function"] for t in self.options["tools"])
        ]
        response = self.client.post(
            self.url,
            headers={"Authorization": f"Bearer {self.key}"},
            json=dict(
                anthropic_version="bedrock-2023-05-31",
                max_tokens=4800,
                system=messages[0]["content"],
                tools=tools,
                messages=self.history,
            ),
        )
        if response.is_error:
            raise RuntimeError(
                f"Bedrock HTTP {response.status_code}: "
                + response.text[:600].replace(self.key, "[redacted]")
            )
        body = response.json()
        blocks = body["content"]
        self.history.append(dict(role="assistant", content=blocks))
        usage = dict(body["usage"])
        usage["total_tokens"] = sum(
            usage.get(k, 0)
            for k in (
                "input_tokens",
                "output_tokens",
                "cache_creation_input_tokens",
                "cache_read_input_tokens",
            )
        )
        self.usage.append(dict(usage=usage))
        reason = body["stop_reason"]
        self.finish_reason = {
            "tool_use": "tool_calls",
            "end_turn": "stop",
            "max_tokens": "length",
            "refusal": "content_filter",
        }.get(reason, reason)
        if reason not in (
            "tool_use",
            "end_turn",
            "max_tokens",
            "refusal",
            "stop_sequence",
        ):
            raise RuntimeError(f"Unexpected Claude stop reason: {reason}")
        self.tool_calls = [
            dict(
                id=b["id"],
                type="function",
                function=dict(name=b["name"], arguments=json.dumps(b["input"])),
            )
            for b in blocks
            if b["type"] == "tool_use"
        ]
        self.empty_content = not blocks
        return "\n".join(b["text"] for b in blocks if b["type"] == "text").strip()
