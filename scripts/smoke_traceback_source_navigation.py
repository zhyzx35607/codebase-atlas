"""Verify traceback source navigation through an isolated CLI installation."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
FRAME_PATTERN = re.compile(r'^  File "([^"]+)", line (\d+), in (.+)$', re.MULTILINE)
SOURCE_PATTERN = re.compile(r"^([ >]) +(\d+) \| (.*)$", re.MULTILINE)
EMPTY_MESSAGE = "未识别到标准 Python traceback 帧。"
EXPECTED_FRAMES = [
    ("main.py", 3, "<module>"),
    ("示例应用/入口.py", 4, "启动"),
    ("示例应用/服务.py", 4, "查询"),
    ("示例应用/仓储.py", 7, "读取记录"),
    ("示例应用/仓储.py", 4, "_递归读取"),
    ("示例应用/仓储.py", 4, "_递归读取"),
    ("示例应用/仓储.py", 3, "_递归读取"),
]


def _sanitize(value: str, replacements: list[tuple[str, str]]) -> str:
    for original, replacement in sorted(replacements, key=lambda item: -len(item[0])):
        value = value.replace(original, replacement)
    return re.sub(r"(https?://)[^\s/@]+:[^\s/@]+@", r"\1<REDACTED>@", value)


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _snapshot(paths: list[Path], root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(paths)
        if path.is_file()
    }


def _write_project(project: Path) -> list[Path]:
    sources = {
        "main.py": "from 示例应用.入口 import 启动\n\n启动()\n",
        "示例应用/__init__.py": "",
        "示例应用/入口.py": "from 示例应用.服务 import 查询\n\ndef 启动():\n    return 查询()\n",
        "示例应用/服务.py": "from 示例应用.仓储 import 读取记录\n\ndef 查询():\n    return 读取记录()\n",
        "示例应用/仓储.py": (
            "def _递归读取(剩余层数):\n"
            "    if 剩余层数 == 0:\n"
            '        raise ValueError("记录不存在")\n'
            "    return _递归读取(剩余层数 - 1)\n\n"
            "def 读取记录():\n"
            "    return _递归读取(2)\n"
        ),
    }
    paths = []
    for relative_path, contents in sources.items():
        path = project / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding="utf-8")
        paths.append(path)
    return paths


def _frames(trace_text: str, project: Path) -> list[tuple[str, int, str]]:
    return [
        (Path(filename).resolve().relative_to(project).as_posix(), int(line), function)
        for filename, line, function in FRAME_PATTERN.findall(trace_text)
    ]


def _change_last_frame(
    trace_text: str, *, path: str | None = None, line: int | None = None
) -> str:
    match = list(FRAME_PATTERN.finditer(trace_text))[-1]
    replacement = (
        f'  File "{path or match.group(1)}", line {line or match.group(2)}, '
        f"in {match.group(3)}"
    )
    return trace_text[: match.start()] + replacement + trace_text[match.end() :]


def _assert_report(
    contents: str,
    *,
    format_name: str,
    frames: list[tuple[str, int, str]],
    project: Path,
    final_message: str | None = None,
) -> None:
    pattern = (
        r'^\[(\d+)\] (\[最终报错帧\] )?File "(.+)", line (\d+), in (.+)$'
        if format_name == "terminal"
        else r"^## (\d+)\. (\[最终报错帧\] )?`(.+):(\d+) in (.+)`$"
    )
    headings = list(re.finditer(pattern, contents, re.MULTILINE))
    actual = [
        (int(match[1]), bool(match[2]), match[3], int(match[4]), match[5])
        for match in headings
    ]
    expected = []
    for index, (relative_path, number, function) in enumerate(frames, start=1):
        source = project / relative_path
        path = (
            str(source)
            if format_name == "terminal" or not source.is_file()
            else relative_path
        )
        expected.append((index, index == len(frames), path, number, function))
    assert actual == expected, (
        f"{format_name} 帧顺序/行号/函数/重复次数不符：\n"
        f"expected={expected!r}\nactual={actual!r}\n{contents}"
    )
    assert "Traceback 源码导航" in contents, contents
    if not frames:
        assert EMPTY_MESSAGE in contents, contents
        assert not SOURCE_PATTERN.search(contents), contents
        assert "最终报错帧" not in contents and 'File "' not in contents, contents
        return

    assert "ValueError: 记录不存在" in contents, contents
    for index, ((relative_path, number, function), heading) in enumerate(
        zip(frames, headings)
    ):
        end = (
            headings[index + 1].start() if index + 1 < len(headings) else len(contents)
        )
        section = contents[heading.end() : end]
        source = project / relative_path
        display_path = relative_path if source.is_file() else str(source)
        if format_name == "terminal":
            assert re.findall(r"^    源码：(.+)$", section, re.MULTILINE) == [
                f"{display_path}:{number}"
            ], section
        else:
            raw = f'File "{source}", line {number}, in {function}'
            assert re.findall(
                r'^`(File ".+", line \d+, in .+)`$', section, re.MULTILINE
            ) == [raw], section

        warning = final_message if index == len(frames) - 1 else None
        assert re.findall(r"^\s*警告：(.*)$", section, re.MULTILINE) == (
            [warning] if warning else []
        ), section
        source_lines: list[tuple[int, str]] = []
        if source.is_file() and warning is None:
            lines = source.read_text(encoding="utf-8").splitlines()
            source_lines = [
                (line, lines[line - 1])
                for line in range(max(1, number - 2), min(len(lines), number + 2) + 1)
            ]
        observed = [
            (int(line), text, marker == ">")
            for marker, line, text in SOURCE_PATTERN.findall(section)
        ]
        assert observed == [
            (line, text, line == number) for line, text in source_lines
        ], f"{format_name} 第 {index + 1} 帧源码上下文不符：{observed!r}\n{section}"


def _prepare_artifacts(requested: Path | None, temporary_root: Path) -> Path:
    artifacts = (
        requested.expanduser().resolve()
        if requested is not None
        else Path(
            tempfile.mkdtemp(
                prefix="traceback-navigation-evidence-", dir=temporary_root
            )
        )
    )
    if not artifacts.is_relative_to(temporary_root):
        raise ValueError(f"证据目录必须位于 TMPDIR 内：{artifacts}")
    if artifacts == REPOSITORY or artifacts.is_relative_to(REPOSITORY):
        raise ValueError("证据目录不能位于源码仓库内")
    if artifacts.exists() and any(artifacts.iterdir()):
        raise ValueError(f"证据目录必须不存在或为空：{artifacts}")
    artifacts.mkdir(parents=True, exist_ok=True)
    return artifacts


def _main(arguments: argparse.Namespace) -> int:
    temporary_root = Path(os.environ.get("TMPDIR", tempfile.gettempdir())).resolve()
    temporary_root.mkdir(parents=True, exist_ok=True)
    artifacts = _prepare_artifacts(arguments.artifacts_dir, temporary_root)
    with tempfile.TemporaryDirectory(
        prefix="atlas-traceback-", dir=temporary_root
    ) as temporary:
        root = Path(temporary)
        replacements = [
            (str(root), "<临时目录>"),
            (str(REPOSITORY), "<源码仓库>"),
            (str(artifacts), "<证据目录>"),
            (str(temporary_root), "<TMPDIR>"),
            (str(Path.home()), "<HOME>"),
        ]
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        environment.pop("PYTHONHOME", None)
        cache = (
            Path(environment.get("UV_CACHE_DIR", temporary_root / "uv-cache"))
            .expanduser()
            .resolve()
        )
        if not cache.is_relative_to(temporary_root):
            cache = temporary_root / "uv-cache"
        environment.update(
            {
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONNOUSERSITE": "1",
                "PYTHONIOENCODING": "utf-8",
                "PYTHON_COLORS": "0",
                "NO_COLOR": "1",
                "UV_CACHE_DIR": str(cache),
                "UV_PYTHON_INSTALL_DIR": str(root / "uv-python"),
                "PIP_CACHE_DIR": str(root / "pip-cache"),
                "XDG_CACHE_HOME": str(root / "xdg-cache"),
                "TMPDIR": str(root),
                "TEMP": str(root),
                "TMP": str(root),
            }
        )
        records = []
        tracked: dict[str, list[Path]] = {}

        def run(
            label: str,
            command: list[str],
            expected_returncode: int = 0,
            *,
            cwd: Path = root,
        ) -> subprocess.CompletedProcess[str]:
            result = subprocess.run(
                command,
                cwd=cwd,
                env=environment,
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=180,
            )
            records.append(
                {
                    "label": label,
                    "command": [
                        _sanitize(argument, replacements) for argument in command
                    ],
                    "cwd": _sanitize(str(cwd), replacements),
                    "returncode": result.returncode,
                    "stdout": _sanitize(result.stdout, replacements),
                    "stderr": _sanitize(result.stderr, replacements),
                }
            )
            _write_json(artifacts / "commands.json", records)
            assert result.returncode == expected_returncode, (
                f"{label} 返回 {result.returncode}，预期 {expected_returncode}：\n"
                f"{shlex.join(command)}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            )
            return result

        try:
            distribution = root / "分发包"
            run(
                "build-wheel",
                ["uv", "build", "--wheel", "--out-dir", str(distribution)],
                cwd=REPOSITORY,
            )
            wheels = list(distribution.glob("codebase_atlas-*.whl"))
            assert len(wheels) == 1, wheels
            virtual_environment = root / "隔离环境"
            run("create-venv", [sys.executable, "-m", "venv", str(virtual_environment)])
            scripts = virtual_environment / ("Scripts" if os.name == "nt" else "bin")
            python = scripts / ("python.exe" if os.name == "nt" else "python")
            atlas = scripts / (
                "codebase-atlas.exe" if os.name == "nt" else "codebase-atlas"
            )
            run(
                "install-wheel",
                [
                    str(python),
                    "-m",
                    "pip",
                    "install",
                    "--disable-pip-version-check",
                    "--no-input",
                    "--no-cache-dir",
                    str(wheels[0]),
                ],
            )
            assert atlas.is_file(), "隔离安装后没有生成正式 CLI 入口"
            provenance = run(
                "installed-import-provenance",
                [
                    str(python),
                    "-c",
                    "import atlas, codebase_atlas; print(atlas.__file__); print(codebase_atlas.__file__)",
                ],
            )
            module_paths = provenance.stdout.splitlines()
            assert len(module_paths) == 2 and all(
                Path(path).resolve().is_relative_to(virtual_environment)
                for path in module_paths
            ), provenance.stdout

            project = root / "示例 项目"
            tracked["source"] = _write_project(project)
            exception = run(
                "native-exception-runner", [str(python), str(project / "main.py")], 1
            )
            assert "Traceback (most recent call last):" in exception.stderr, (
                exception.stderr
            )
            assert exception.stderr.rstrip().endswith("ValueError: 记录不存在"), (
                exception.stderr
            )
            assert _frames(exception.stderr, project) == EXPECTED_FRAMES, (
                exception.stderr
            )
            missing = _change_last_frame(
                exception.stderr, path=str(project / "示例应用/缺失文件.py")
            )
            out_of_range = _change_last_frame(exception.stderr, line=9999)
            texts = {
                "native": exception.stderr,
                "missing-source": missing,
                "out-of-range": out_of_range,
                "non-traceback": "这不是 Python traceback。\n只有普通说明，没有调用帧。\n",
            }
            inputs = {}
            (artifacts / "inputs").mkdir()
            for name, text in texts.items():
                path = root / f"{name}.txt"
                path.write_text(text, encoding="utf-8")
                inputs[name] = path
                (artifacts / "inputs" / path.name).write_text(
                    _sanitize(text, replacements), encoding="utf-8"
                )
            tracked["input"] = list(inputs.values())
            before = {kind: _snapshot(paths, root) for kind, paths in tracked.items()}
            for kind, hashes in before.items():
                _write_json(artifacts / f"{kind}-hashes-before.json", hashes)

            def report(
                label: str, stack: Path, format_name: str, output: Path | None = None
            ) -> str:
                command = [
                    str(atlas),
                    "traceback",
                    str(stack),
                    "--source-root",
                    str(project),
                    "--format",
                    format_name,
                ]
                if output is not None:
                    command.extend(["--output", str(output)])
                result = run(label, command)
                assert not result.stderr, result.stderr
                if output is not None:
                    assert (
                        result.stdout == f"已生成 traceback 源码导航报告：{output}\n"
                    ), result.stdout
                content = (
                    result.stdout
                    if output is None
                    else output.read_text(encoding="utf-8")
                )
                suffix = "md" if format_name == "markdown" else "txt"
                (artifacts / f"{label}.report.{suffix}").write_text(
                    _sanitize(content, replacements), encoding="utf-8"
                )
                return content

            empty_report = root / "普通输入报告.md"
            for name, warning in (
                ("native", None),
                ("missing-source", "源码文件不存在或不是普通文件，未读取源码。"),
                ("out-of-range", "目标行超出文件范围（共 7 行）。"),
                ("non-traceback", None),
            ):
                expected_frames = _frames(texts[name], project)
                for format_name in ("terminal", "markdown"):
                    output = None
                    if format_name == "markdown":
                        output = (
                            empty_report
                            if name == "non-traceback"
                            else root / f"{name} 导航.md"
                        )
                    content = report(
                        f"{name}-{format_name}", inputs[name], format_name, output
                    )
                    _assert_report(
                        content,
                        format_name=format_name,
                        frames=expected_frames,
                        project=project,
                        final_message=warning,
                    )

            for label, stack, target in (
                (
                    "existing-source-output",
                    inputs["native"],
                    project / "示例应用/仓储.py",
                ),
                ("existing-input-output", inputs["native"], inputs["native"]),
                (
                    "empty-source-output",
                    inputs["non-traceback"],
                    project / "示例应用/仓储.py",
                ),
                (
                    "empty-input-output",
                    inputs["non-traceback"],
                    inputs["non-traceback"],
                ),
                ("existing-empty-report-output", inputs["non-traceback"], empty_report),
            ):
                original = target.read_bytes()
                refused = run(
                    label,
                    [
                        str(atlas),
                        "traceback",
                        str(stack),
                        "--source-root",
                        str(project),
                        "--output",
                        str(target),
                    ],
                    2,
                )
                assert not refused.stdout, refused.stdout
                assert (
                    "报告文件已存在，为避免覆盖堆栈或源码，未写入" in refused.stderr
                ), refused.stderr
                assert "Traceback (most recent call last):" not in refused.stderr, (
                    refused.stderr
                )
                assert target.read_bytes() == original, f"--output 覆盖了 {target}"

            after = {kind: _snapshot(paths, root) for kind, paths in tracked.items()}
            for kind, hashes in after.items():
                _write_json(artifacts / f"{kind}-hashes-after.json", hashes)
            assert after == before, "traceback 导航过程改动了源码或 traceback 输入"
            _write_json(
                artifacts / "result.json",
                {
                    "status": "passed",
                    "commands": len(records),
                    "source_unchanged": True,
                    "inputs_unchanged": True,
                },
            )
            print(
                "验收通过：隔离安装 CLI 逐帧核验终端/Markdown，覆盖缺失/越界/空报告与拒绝覆盖。"
            )
            print(f"完整脱敏证据：{artifacts}")
            for path, line, function in EXPECTED_FRAMES:
                print(f"  {path}:{line} in {function}")
        except (
            AssertionError,
            OSError,
            RuntimeError,
            subprocess.SubprocessError,
            ValueError,
        ) as error:
            safe_error = _sanitize(str(error), replacements)
            for kind, paths in tracked.items():
                _write_json(
                    artifacts / f"{kind}-hashes-on-failure.json", _snapshot(paths, root)
                )
            (artifacts / "failure.txt").write_text(safe_error + "\n", encoding="utf-8")
            _write_json(
                artifacts / "result.json", {"status": "failed", "error": safe_error}
            )
            print(f"烟测失败：{safe_error}\n保留证据：{artifacts}", file=sys.stderr)
            return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--artifacts-dir", type=Path, help="保留完整脱敏证据（必须位于 TMPDIR）"
    )
    return _main(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
