from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

from .. import indexer

_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_TEST_PARTS = {"test", "tests", "testing"}


def _git(
    repo: Path, *arguments: str, check: bool = True
) -> subprocess.CompletedProcess[bytes]:
    result = subprocess.run(
        ["git", "-C", str(repo), *arguments],
        capture_output=True,
        check=False,
    )
    if check and result.returncode:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(message or f"git {' '.join(arguments)} failed")
    return result


def _resolve_revision(repo: Path, revision: str) -> str:
    result = _git(
        repo, "rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}"
    )
    return result.stdout.decode("ascii").strip()


def _changed_paths(repo: Path, base: str, head: str) -> list[dict[str, str]]:
    result = _git(repo, "diff", "--no-renames", "--name-status", "-z", base, head, "--")
    fields = result.stdout.decode("utf-8", errors="surrogateescape").split("\0")
    changed: list[dict[str, str]] = []
    cursor = 0
    while cursor < len(fields) and fields[cursor]:
        status = fields[cursor]
        path = fields[cursor + 1]
        changed.append({"path": path, "status": status[0]})
        cursor += 2
    return changed


def _line_changes(
    repo: Path, base: str, head: str, path: str
) -> tuple[list[tuple[int, int]], list[tuple[int, int]], int, int]:
    result = _git(
        repo,
        "diff",
        "--no-ext-diff",
        "--no-color",
        "--unified=0",
        base,
        head,
        "--",
        path,
    )
    added: list[tuple[int, int]] = []
    removed: list[tuple[int, int]] = []
    added_count = 0
    removed_count = 0
    for line in result.stdout.decode("utf-8", errors="replace").splitlines():
        match = _HUNK.match(line)
        if not match:
            continue
        old_start, old_count, new_start, new_count = match.groups()
        old_start, new_start = int(old_start), int(new_start)
        old_count = int(old_count or "1")
        new_count = int(new_count or "1")
        if old_count:
            removed.append((old_start, old_start + old_count - 1))
        if new_count:
            added.append((new_start, new_start + new_count - 1))
        added_count += new_count
        removed_count += old_count
    return added, removed, added_count, removed_count


def _snapshot(repo: Path, revision: str, destination: Path) -> None:
    tree = _git(repo, "ls-tree", "-rz", "--full-tree", revision).stdout
    python_files: list[tuple[str, str]] = []
    for entry in tree.split(b"\0"):
        if not entry:
            continue
        metadata, raw_path = entry.split(b"\t", 1)
        mode, object_type, object_id = metadata.split()
        relative_name = raw_path.decode("utf-8", errors="surrogateescape")
        relative = PurePosixPath(relative_name)
        if object_type != b"blob" or mode == b"120000" or relative.suffix != ".py":
            continue
        if relative.is_absolute() or ".." in relative.parts:
            continue
        if any(part in indexer.SKIP_DIRECTORIES for part in relative.parts):
            continue
        python_files.append((relative_name, object_id.decode("ascii")))

    if not python_files:
        return
    batch = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "--batch"],
        input="".join(f"{object_id}\n" for _, object_id in python_files).encode(
            "ascii"
        ),
        capture_output=True,
        check=False,
    )
    if batch.returncode:
        message = batch.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(message or "git cat-file --batch failed")

    cursor = 0
    for relative_name, _ in python_files:
        header_end = batch.stdout.index(b"\n", cursor)
        header = batch.stdout[cursor:header_end].split()
        size = int(header[2])
        cursor = header_end + 1
        source = batch.stdout[cursor : cursor + size]
        cursor += size + 1
        target = destination.joinpath(*PurePosixPath(relative_name).parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source)


def _index_snapshot(repo: Path, revision: str, directory: Path) -> dict[str, Any]:
    root = directory / "source"
    root.mkdir()
    _snapshot(repo, revision, root)
    return indexer.scan(root, directory / "atlas")


def _line_overlaps(symbol: dict[str, Any], ranges: list[tuple[int, int]]) -> bool:
    first_line = symbol.get("start_lineno", symbol["lineno"])
    return any(
        first_line <= end and symbol["end_lineno"] >= start for start, end in ranges
    )


def _symbol_key(symbol: dict[str, Any]) -> tuple[str, str, str]:
    return symbol["module"], symbol["qualname"], symbol["kind"]


def _file_symbol(symbol: dict[str, Any], change: str) -> dict[str, Any]:
    return {
        "id": symbol["id"],
        "name": symbol["name"],
        "qualname": symbol["qualname"],
        "kind": symbol["kind"],
        "path": symbol["path"],
        "lineno": symbol["lineno"],
        "change": change,
    }


def _specific_symbols(
    symbols: list[dict[str, Any]], ranges: list[tuple[int, int]]
) -> list[dict[str, Any]]:
    matched = [symbol for symbol in symbols if _line_overlaps(symbol, ranges)]
    selected = []
    for symbol in matched:
        definition_touched = any(
            start <= symbol["lineno"] <= end for start, end in ranges
        )
        is_container = any(
            other is not symbol
            and other["lineno"] >= symbol["lineno"]
            and other["end_lineno"] <= symbol["end_lineno"]
            and other["qualname"].startswith(symbol["qualname"] + ".")
            and _line_overlaps(other, ranges)
            for other in matched
        )
        if not is_container or definition_touched:
            selected.append(symbol)
    return selected


def _module_by_path(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {module["path"]: module for module in data["modules"]}


def _module_importers(data: dict[str, Any], target_module: str) -> list[dict[str, str]]:
    importers = []
    for module in data["modules"]:
        if module["name"] == target_module:
            continue
        edges = [
            item
            for item in module["imports"]
            if item["resolved"] and item["target"] == target_module
        ]
        if edges:
            importers.append(
                {
                    "module": module["name"],
                    "path": module["path"],
                    "line": edges[0]["line"],
                }
            )
    return importers


def _public_api(symbol: dict[str, Any], data: dict[str, Any]) -> bool:
    if symbol["name"].startswith("_"):
        return False
    if any(part.startswith("_") for part in PurePosixPath(symbol["path"]).parts[:-1]):
        return False
    if "." not in symbol["qualname"]:
        return True
    for module in data["modules"]:
        if PurePosixPath(module["path"]).name != "__init__.py":
            continue
        if any(
            item["statement"] == "from"
            and item["module"] == symbol["module"]
            and item["name"] == symbol["name"]
            for item in module["imports"]
        ):
            return True
    return False


def _entry_points(symbol: dict[str, Any], data: dict[str, Any]) -> list[str]:
    module = symbol["module"]
    entries = set()
    for package in data["modules"]:
        if PurePosixPath(package["path"]).name != "__init__.py":
            continue
        for imported in package["imports"]:
            if (
                imported["statement"] == "from"
                and imported["module"] == module
                and imported["name"] == symbol["name"]
            ):
                package_name = package["name"]
                if PurePosixPath(package["path"]).parts[0] == "src":
                    package_name = package_name.removeprefix("src.")
                entries.add(f"{package_name}.{imported['alias'] or imported['name']}")
    if not entries:
        source_module = module
        source = next(
            (item for item in data["modules"] if item["name"] == module), None
        )
        if source and PurePosixPath(source["path"]).parts[0] == "src":
            source_module = source_module.removeprefix("src.")
        entries.add(f"{source_module}.{symbol['qualname']}")
    return sorted(entries)


def _callers(symbol: dict[str, Any], data: dict[str, Any]) -> list[dict[str, Any]]:
    symbol_id = symbol["id"]
    by_id = {item["id"]: item for item in data["symbols"]}
    callers = []
    seen: set[tuple[str, int]] = set()
    for reference in data["references"]:
        if reference["to"] != symbol_id:
            continue
        caller = by_id.get(reference["from"])
        path = caller["path"] if caller else reference["path"]
        line = reference["line"]
        key = path, line
        if key in seen:
            continue
        seen.add(key)
        callers.append(
            {
                "name": caller["name"] if caller else "module-level code",
                "qualname": caller["qualname"] if caller else "<module>",
                "module": caller["module"] if caller else Path(path).stem,
                "path": path,
                "line": line,
                "confidence": reference["confidence"],
                "source": reference.get("source", ""),
            }
        )
    return sorted(
        callers, key=lambda item: (item["path"], item["line"], item["qualname"])
    )


def _test_paths(data: dict[str, Any]) -> set[str]:
    return {
        module["path"]
        for module in data["modules"]
        if "test" in module["path"].lower().split("/")[-1]
        or any(
            part.lower() in _TEST_PARTS
            for part in PurePosixPath(module["path"]).parts[:-1]
        )
    }


def _nearby_tests(symbol: dict[str, Any], data: dict[str, Any]) -> list[str]:
    tests = _test_paths(data)
    stem = Path(symbol["path"]).stem
    candidates = {f"test_{stem}.py", f"{stem}_test.py"}
    candidates.update(
        f"{prefix}/{name}"
        for prefix in ("test", "tests")
        for name in (f"test_{stem}.py", f"{stem}_test.py")
    )
    source_parts = PurePosixPath(symbol["path"]).parts[:-1]
    candidates.update(
        "/".join((*source_parts, name))
        for name in (f"test_{stem}.py", f"{stem}_test.py")
    )
    candidates.update(
        "/".join((prefix, *source_parts, name))
        for prefix in ("test", "tests")
        for name in (f"test_{stem}.py", f"{stem}_test.py")
    )
    related = tests & candidates
    caller_ids = {
        reference["from"]
        for reference in data["references"]
        if reference["to"] == symbol["id"] and reference["from"]
    }
    for module in data["modules"]:
        if module["path"] not in tests:
            continue
        if any(
            reference["to"] == symbol["id"] or reference["to"] in caller_ids
            for reference in module["references"]
        ):
            related.add(module["path"])
    return sorted(related)


def _risk_summary(
    symbol: dict[str, Any], change: str, data: dict[str, Any]
) -> dict[str, Any]:
    callers = _callers(symbol, data)
    importers = _module_importers(data, symbol["module"])
    public = _public_api(symbol, data)
    entry_points = _entry_points(symbol, data) if public else []
    nearby_tests = _nearby_tests(symbol, data)
    missing_tests = not nearby_tests
    static_callers = sum(caller["confidence"] == "static" for caller in callers)
    heuristic_callers = len(callers) - static_callers
    score = (
        static_callers * 4
        + heuristic_callers * 2
        + len(importers) * 2
        + int(public) * 5
        + int(missing_tests) * 3
    )
    if change in {"added", "modified"}:
        score += 2
    return {
        "symbol": {
            "id": symbol["id"],
            "name": symbol["name"],
            "qualname": symbol["qualname"],
            "kind": symbol["kind"],
            "module": symbol["module"],
            "path": symbol["path"],
            "lineno": symbol["lineno"],
            "change": change,
        },
        "score": score,
        "public_api": public,
        "entry_points": entry_points,
        "callers": callers,
        "importers": importers,
        "nearby_tests": nearby_tests,
        "missing_tests": missing_tests,
    }


def _checklist(risks: list[dict[str, Any]]) -> list[str]:
    checklist = [
        "- [ ] Review the changed-file diff and confirm the intended behavior."
    ]
    for risk in risks[:5]:
        symbol = risk["symbol"]
        checklist.append(
            f"- [ ] Review callers and imports affected by `{symbol['qualname']}` in `{symbol['path']}`."
        )
        if risk["public_api"]:
            checklist.append(
                f"- [ ] Check compatibility for the public API `{symbol['qualname']}`."
            )
        if risk["missing_tests"]:
            checklist.append(
                f"- [ ] Add or update a nearby test for `{symbol['qualname']}`."
            )
    return checklist


def analyze(repo: str | Path, base: str, head: str) -> dict[str, Any]:
    """Analyze changed Python symbols and their direct downstream impact."""
    project = Path(repo).expanduser().resolve()
    if not project.is_dir():
        raise ValueError(f"repository directory does not exist: {project}")
    base_commit = _resolve_revision(project, base)
    head_commit = _resolve_revision(project, head)
    changed = _changed_paths(project, base_commit, head_commit)

    with tempfile.TemporaryDirectory(prefix="codebase-atlas-review-") as temporary:
        workspace = Path(temporary)
        with tempfile.TemporaryDirectory(
            prefix="base-", dir=workspace
        ) as base_temporary:
            base_data = _index_snapshot(project, base_commit, Path(base_temporary))
        with tempfile.TemporaryDirectory(
            prefix="head-", dir=workspace
        ) as head_temporary:
            head_data = _index_snapshot(project, head_commit, Path(head_temporary))

    base_modules = _module_by_path(base_data)
    head_modules = _module_by_path(head_data)
    base_symbols = {_symbol_key(symbol): symbol for symbol in base_data["symbols"]}
    head_symbols = {_symbol_key(symbol): symbol for symbol in head_data["symbols"]}
    risks_by_key: dict[
        tuple[str, str, str], tuple[dict[str, Any], str, dict[str, Any]]
    ] = {}
    file_records = []

    for change in changed:
        path = change["path"]
        added_ranges, removed_ranges, added_count, removed_count = _line_changes(
            repo=project, base=base_commit, head=head_commit, path=path
        )
        current_module = head_modules.get(path)
        old_module = base_modules.get(path)
        new_candidates = (
            _specific_symbols(current_module["symbols"], added_ranges)
            if current_module
            else []
        )
        old_candidates = (
            _specific_symbols(old_module["symbols"], removed_ranges)
            if old_module
            else []
        )
        changed_symbols: list[dict[str, Any]] = []

        for old_symbol in old_candidates:
            key = _symbol_key(old_symbol)
            current = head_symbols.get(key)
            if current:
                risks_by_key[key] = (current, "modified", head_data)
                changed_symbols.append(_file_symbol(current, "modified"))
            else:
                risks_by_key[key] = (old_symbol, "deleted", base_data)
                changed_symbols.append(_file_symbol(old_symbol, "deleted"))

        for symbol in new_candidates:
            key = _symbol_key(symbol)
            change_kind = "modified" if key in base_symbols else "added"
            risks_by_key[key] = (symbol, change_kind, head_data)
            if not any(
                item["qualname"] == symbol["qualname"] for item in changed_symbols
            ):
                changed_symbols.append(_file_symbol(symbol, change_kind))

        if (
            not changed_symbols
            and (current_module or old_module)
            and (added_ranges or removed_ranges)
        ):
            module = current_module or old_module
            data = head_data if current_module else base_data
            module_change = (
                "modified"
                if current_module and old_module
                else "added"
                if current_module
                else "deleted"
            )
            synthetic = {
                "id": f"{module['id']}:<module>",
                "name": module["name"],
                "qualname": "<module>",
                "kind": "module",
                "module": module["name"],
                "path": path,
                "lineno": added_ranges[0][0] if added_ranges else 1,
                "end_lineno": added_ranges[-1][1] if added_ranges else 1,
            }
            risks_by_key[
                (synthetic["module"], synthetic["qualname"], synthetic["kind"])
            ] = (synthetic, module_change, data)
            changed_symbols.append(_file_symbol(synthetic, module_change))

        file_records.append(
            {
                "path": path,
                "status": change["status"],
                "added": added_count,
                "deleted": removed_count,
                "symbols": changed_symbols,
                "errors": [
                    module["error"]
                    for module in (current_module, old_module)
                    if module and module.get("error")
                ],
            }
        )

    risks = [
        _risk_summary(symbol, change, data)
        for symbol, change, data in risks_by_key.values()
    ]
    risks.sort(
        key=lambda risk: (
            -risk["score"],
            risk["symbol"]["path"],
            risk["symbol"]["lineno"],
            risk["symbol"]["qualname"],
        )
    )
    return {
        "repo": str(project),
        "base": base,
        "head": head,
        "files": file_records,
        "risks": risks,
        "checklist": _checklist(risks),
    }
