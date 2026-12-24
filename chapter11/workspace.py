"""Agent-owned text files. The experiment directory is never a tool root."""

import re
from pathlib import Path
from tempfile import NamedTemporaryFile


def validate_path(path):
    if (
        not isinstance(path, str)
        or len(path) > 160
        or not path.startswith("workspace/")
    ):
        raise ValueError("Use workspace/<relative path>")
    parts = path.split("/")[1:]
    if len(parts) > 8 or any(
        not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_. -]{0,79}", part) for part in parts
    ):
        raise ValueError(
            "Use simple relative names without hidden or parent directories"
        )


def validate_files(files):
    if len(files) > 64 or sum(map(len, files.values())) > 120000:
        raise ValueError("Workspace limit: 64 files and 120000 characters")
    paths = {}
    for path in files:
        validate_path(path)
        current = ""
        for part in path.split("/"):
            current += "/" + part
            key = current.lower()
            entry = (current, current[1:] == path)
            if paths.setdefault(key, entry) != entry:
                raise ValueError("File/directory or case collision")


def root_for(notebook):
    return notebook.with_name(notebook.name + ".files")


def load_files(notebook):
    root = root_for(notebook)
    if root.is_symlink() or notebook.is_symlink():
        raise ValueError("Linked workspace or notebook")
    files = {}
    if root.exists():
        if not root.is_dir():
            raise ValueError("Expected workspace directory")
        for item in sorted(root.rglob("*")):
            if item.is_symlink():
                raise ValueError("Linked workspace entry")
            if item.is_dir():
                continue
            key = "workspace/" + item.relative_to(root).as_posix()
            validate_path(key)
            if (
                not item.is_file()
                or item.stat().st_nlink != 1
                or item.stat().st_size > 480000
            ):
                raise ValueError("Expected regular workspace text file")
            files[key] = item.read_text()
            validate_files(files)
    return files


def save_changes(notebook, before, after):
    if load_files(notebook) != before:
        raise RuntimeError("Workspace changed during review")
    root = root_for(notebook)
    for key in sorted(before.keys() | after.keys()):
        if before.get(key) == after.get(key):
            continue
        path = root / key.removeprefix("workspace/")
        if key not in after:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as tmp:
                tmp.write(after[key])
            Path(tmp.name).replace(path)
