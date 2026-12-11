"""Exercise the offline TODO browser against a checked-out source repository."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit

from playwright.sync_api import sync_playwright


def _visible_rows(page) -> list[dict[str, str]]:
    return page.locator("tr[data-todo-row]:visible").evaluate_all(
        "rows => rows.map(row => ({path: row.dataset.file, marker: row.dataset.marker, "
        "text: row.querySelector('td code').textContent}))"
    )


def _recorded_request_url(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme == "file":
        filename = Path(unquote(parsed.path)).name
        return f"file://<local-html>/{filename}"
    return f"{parsed.scheme}://{parsed.netloc}"


def _verify_source_link(
    page, source_root: Path, relative_path: str, line: int, screenshot: Path
) -> dict:
    source_path = source_root / relative_path
    expected_lines = source_path.read_text(encoding="utf-8").splitlines()
    expected_line = expected_lines[line - 1]
    link = page.locator("a[data-source-link]").filter(
        has_text=f"{relative_path}:{line}"
    )
    link.click()

    anchor = unquote(link.get_attribute("href").removeprefix("#"))
    target = page.locator(f"#{anchor}")
    target.wait_for(state="visible")
    target.scroll_into_view_if_needed()
    details = target.locator("xpath=ancestor::details")
    assert details.evaluate("element => element.open")
    actual_line = target.locator(".line-text").text_content()
    assert actual_line == expected_line, (actual_line, expected_line)

    start = max(1, line - 2)
    end = min(len(expected_lines), line + 2)
    context = []
    for number in range(start, end + 1):
        rendered_line = details.locator(".code-line").nth(number - 1)
        actual_context_line = rendered_line.locator(".line-text").text_content()
        assert actual_context_line == expected_lines[number - 1]
        context.append({"line": number, "text": actual_context_line})

    page.screenshot(path=str(screenshot))
    return {
        "path": relative_path,
        "line": line,
        "source_line": expected_line,
        "context": context,
        "highlighted": "source-target" in target.get_attribute("class"),
        "source_details_open": details.evaluate("element => element.open"),
        "screenshot": screenshot.name,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--html", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--chromium", type=Path, required=True)
    args = parser.parse_args()

    html_path = args.html.resolve()
    source_root = args.source_root.resolve()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    commit = subprocess.run(
        ["git", "-C", str(source_root), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    requests_seen: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True, executable_path=str(args.chromium.resolve())
        )
        page = browser.new_page(
            accept_downloads=True, viewport={"width": 1400, "height": 920}
        )
        page.on("request", lambda request: requests_seen.append(request.url))
        page.goto(html_path.as_uri(), wait_until="load")

        all_rows = page.locator("tr[data-todo-row]")
        initial_count = all_rows.count()
        assert initial_count >= 2

        marker_filter = page.locator("#marker-filter")
        marker_filter.select_option("TODO")
        marker_rows = _visible_rows(page)
        assert marker_rows and all(row["marker"] == "TODO" for row in marker_rows)

        marker_filter.select_option("")
        path_filter = page.locator("#path-filter")
        path_filter.fill("src/requests")
        path_rows = _visible_rows(page)
        assert len(path_rows) == 2
        assert all(row["path"].startswith("src/requests/") for row in path_rows)

        path_filter.fill("")
        keyword_filter = page.locator("#todo-search")
        keyword_filter.fill("3.0.0")
        keyword_rows = _visible_rows(page)
        assert len(keyword_rows) == 1
        assert "3.0.0" in keyword_rows[0]["text"]

        marker_filter.select_option("TODO")
        path_filter.fill("src/requests")
        combined_rows = _visible_rows(page)
        assert len(combined_rows) == 1
        assert combined_rows[0]["path"] == "src/requests/adapters.py"
        page.screenshot(path=str(output_dir / "filtered-results.png"))

        with page.expect_download() as download_info:
            page.locator("#export-markdown").click()
        download = download_info.value
        markdown_path = output_dir / download.suggested_filename
        download.save_as(str(markdown_path))
        markdown = markdown_path.read_text(encoding="utf-8")
        assert markdown.endswith("\n")
        assert (
            len([line for line in markdown.splitlines() if line.startswith("- [ ]")])
            == 1
        )
        assert "src/requests/adapters.py:663" in markdown
        assert "Remove this in 3.0.0" in markdown
        assert "src/requests/hooks.py" not in markdown

        marker_filter.select_option("")
        path_filter.fill("")
        keyword_filter.fill("")
        source_checks = [
            _verify_source_link(
                page,
                source_root,
                "src/requests/adapters.py",
                663,
                output_dir / "source-adapters-663.png",
            ),
            _verify_source_link(
                page,
                source_root,
                "src/requests/hooks.py",
                19,
                output_dir / "source-hooks-19.png",
            ),
        ]
        assert all(check["highlighted"] for check in source_checks)
        assert all(check["source_details_open"] for check in source_checks)
        assert all(
            not request.startswith(("http://", "https://")) for request in requests_seen
        )

        record = {
            "repository": "psf/requests",
            "commit": commit,
            "browser": "Chromium " + browser.version,
            "playwright": importlib.metadata.version("playwright"),
            "html_mode": "file:// offline",
            "network_requests": [_recorded_request_url(url) for url in requests_seen],
            "counts": {
                "initial": initial_count,
                "marker_todo": len(marker_rows),
                "path_src_requests": len(path_rows),
                "keyword_3_0_0": len(keyword_rows),
                "combined_todo_src_requests_3_0_0": len(combined_rows),
            },
            "markdown_export": {
                "file": markdown_path.name,
                "bytes": markdown_path.stat().st_size,
                "newline_terminated": markdown.endswith("\n"),
                "exported_items": 1,
                "source": "src/requests/adapters.py:663",
            },
            "source_navigation": source_checks,
        }
        (output_dir / "browser-checks.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        browser.close()

    print(json.dumps(record, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
