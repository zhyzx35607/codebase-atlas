import json
import os
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path


class _ReportLinks(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.links: list[tuple[str, str]] = []
        self.current_link: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if element_id := attributes.get("id"):
            self.ids.add(element_id)
        if tag == "a" and (href := attributes.get("href")):
            self.current_link = href

    def handle_data(self, data: str) -> None:
        if self.current_link is not None and data.strip():
            self.links.append((self.current_link, data.strip()))
            self.current_link = None


def test_todo_map_cli_reports_custom_markers_and_clickable_html(tmp_path: Path) -> None:
    project = tmp_path / "shop"
    project.mkdir()
    source = """# TODO: add an order retry policy.
# FIXME: release the inventory lock after errors.
# UX: show the restock date on product cards.
# LATER: report inventory drift to the operations team.
"""
    source_path = project / "catalog.py"
    source_path.write_text(source, encoding="utf-8")
    html_path = tmp_path / "reports" / "todo-map.html"

    environment = os.environ.copy()
    source_root = str(Path(__file__).resolve().parents[1] / "src")
    environment["PYTHONPATH"] = os.pathsep.join(
        part for part in (source_root, environment.get("PYTHONPATH", "")) if part
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "codebase_atlas",
            "todo-map",
            str(project),
            "--marker",
            "UX",
            "--marker",
            "LATER",
            "--format",
            "json",
            "--html",
            str(html_path),
        ],
        check=True,
        capture_output=True,
        text=True,
        env=environment,
    )

    items = json.loads(result.stdout)["items"]
    assert [
        (item["source_path"], item["lineno"], item["marker"], item["text"])
        for item in items
    ] == [
        ("catalog.py", 1, "TODO", "# TODO: add an order retry policy."),
        ("catalog.py", 2, "FIXME", "# FIXME: release the inventory lock after errors."),
        ("catalog.py", 3, "UX", "# UX: show the restock date on product cards."),
        (
            "catalog.py",
            4,
            "LATER",
            "# LATER: report inventory drift to the operations team.",
        ),
    ]

    report = html_path.read_text(encoding="utf-8")
    links = _ReportLinks()
    links.feed(report)
    location_links = [
        (href, label) for href, label in links.links if label.startswith("catalog.py:")
    ]
    assert [label for _, label in location_links] == [
        "catalog.py:1",
        "catalog.py:2",
        "catalog.py:3",
        "catalog.py:4",
    ]
    assert all(
        href.startswith("#source-") and href[1:] in links.ids
        for href, _ in location_links
    )
    assert all(line.strip() in report for line in source.splitlines())

    if os.name == "posix":
        import pty

        master, slave = pty.openpty()
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "codebase_atlas",
                "todo-map",
                str(project),
                "--marker",
                "UX",
                "--marker",
                "LATER",
            ],
            stdout=slave,
            env=environment,
        )
        os.close(slave)
        terminal_output = bytearray()
        while True:
            try:
                chunk = os.read(master, 4096)
            except OSError:
                break
            if not chunk:
                break
            terminal_output.extend(chunk)
        os.close(master)
        assert process.wait() == 0
        terminal_output = terminal_output.decode()
        source_uri = source_path.resolve().as_uri()
        assert (
            f"\x1b]8;;{source_uri}#L1\x1b\\catalog.py:1\x1b]8;;\x1b\\"
            in terminal_output
        )
        assert (
            f"\x1b]8;;{source_uri}#L3\x1b\\catalog.py:3\x1b]8;;\x1b\\"
            in terminal_output
        )
        assert (
            f"\x1b]8;;{source_uri}#L4\x1b\\catalog.py:4\x1b]8;;\x1b\\"
            in terminal_output
        )
