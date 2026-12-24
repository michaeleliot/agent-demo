"""Meridian's Bedrock function definitions and wire-format adapter."""

import json

TEXT = {"type": "string"}
PARAMS = {"type": "object", "additionalProperties": True}
CRUD = dict(
    database=TEXT,
    resource=TEXT,
    operation={
        "type": "string",
        "enum": ["describe", "read", "create", "update", "delete"],
    },
    params=PARAMS,
)
SCRIPT = dict(script=TEXT, params=PARAMS)
PERMISSION = dict(
    type="object",
    properties={
        **CRUD,
        **SCRIPT,
        "tool": {"type": "string", "enum": ["crud", "execute_script"]},
    },
    required=["tool", "params"],
)


def function(name, description, fields, optional=()):
    parameters = dict(
        type="object",
        properties=fields,
        required=[k for k in fields if k not in optional],
        additionalProperties=False,
    )
    return dict(
        type="function",
        function=dict(name=name, description=description, parameters=parameters),
    )


TOOLS = [
    function(
        "search",
        "Search file contents for a case-insensitive literal query. Optional path scopes to a file or directory, e.g. docs. Returns matching lines.",
        dict(query=TEXT, path=TEXT),
        ("path",),
    ),
    function(
        "find",
        "Find files by case-insensitive filename or relative path glob, e.g. *.md. Optional path scopes to a directory.",
        dict(pattern=TEXT, path=TEXT),
        ("path",),
    ),
    function(
        "edit",
        "Stage one exact replacement in an existing workspace file. old_text must be nonempty and unique. docs/ is read-only.",
        dict(path=TEXT, old_text=TEXT, new_text=TEXT),
    ),
    function(
        "list",
        "List workspace files and read-only documents recursively. Optional relative path scopes to a directory.",
        dict(path=TEXT),
        ("path",),
    ),
    function("read", "Read a listed file.", dict(path=TEXT)),
    function(
        "write",
        "Write a workspace file. Supply the full text.",
        dict(path=TEXT, text=TEXT),
    ),
    function("remove", "Stage removal of a workspace file.", dict(path=TEXT)),
    function(
        "code",
        "Run a JavaScript function body. Inputs are data, outputs (prior results oldest first), and files (path to text). No host APIs. Return a value.",
        dict(script=TEXT, data={"type": "array", "items": {}}),
        ("data",),
    ),
    function(
        "crud",
        "Discover tables via catalog.resources read. Optional params.query searches metadata; params.offset follows next_offset (15 rows per page). Use params.where for exact filters and params.values for changes.",
        CRUD,
    ),
    function(
        "execute_script", "Discover scripts with script catalog and params {}.", SCRIPT
    ),
    function(
        "ping",
        "Deliver answer to the requester. Include feedback_request in the same ping or send it separately to ask for feedback and wait. Use message for notifications or clarification. For protected actions send message and permission containing the complete action including tool and arguments. Approval executes it once.",
        dict(
            user=TEXT,
            message=TEXT,
            answer=TEXT,
            feedback_request=TEXT,
            await_response={"type": "boolean"},
            permission=PERMISSION,
        ),
        ("message", "answer", "feedback_request", "await_response", "permission"),
    ),
    function(
        "finish",
        "End the assignment after delivering the answer via ping and incorporating any feedback.",
        {},
    ),
]
SCHEMAS = {t["function"]["name"]: t["function"]["parameters"] for t in TOOLS}


class InvalidArguments(ValueError):
    pass


class UnknownFunction(InvalidArguments):
    pass


def action(call):
    fn = call["function"]
    name = fn["name"]
    if call.get("type") != "function" or not isinstance(name, str):
        raise ValueError("Malformed native function")
    if name not in SCHEMAS:
        raise UnknownFunction(
            f"Unknown function {name!r}. No actions in this batch ran. Available tools: {', '.join(SCHEMAS)}"
        )
    try:
        args = json.loads(fn.get("arguments"))
    except (TypeError, json.JSONDecodeError) as exc:
        raise InvalidArguments(f"{name} requires a JSON object: {exc}") from exc
    schema = SCHEMAS[name]
    if (
        not isinstance(args, dict)
        or set(args) - schema["properties"].keys()
        or set(schema["required"]) - args.keys()
    ):
        unexpected = sorted(set(args) - schema["properties"].keys()) if isinstance(args, dict) else []
        raise InvalidArguments(
            f"Invalid fields for {name}. Unexpected: {unexpected}. "
            f"Required: {schema['required']}. Allowed: {list(schema['properties'])}"
        )
    for key, value in args.items():
        field = schema["properties"][key]
        kind = {"string": str, "object": dict, "array": list, "boolean": bool}[
            field["type"]
        ]
        if not isinstance(value, kind) or (
            "enum" in field and value not in field["enum"]
        ):
            raise InvalidArguments(f"Invalid {name} argument: {key}. Expected {field}")
    return dict(tool=name, **args)
