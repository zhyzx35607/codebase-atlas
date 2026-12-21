"""Build and exercise the installed ``atlas direct-callers`` command."""

from __future__ import annotations

import ast
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
FIXTURE_PACKAGE = (
    REPOSITORY / "examples" / "direct_callers" / "project" / "direct_caller_demo"
)
TARGET = "direct_caller_demo.pricing.target"


def _run(
    command: list[str], *, cwd: Path, environment: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=cwd,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=240,
    )
    rendered = shlex.join(command)
    print(f"命令：{rendered}")
    print(f"退出码：{result.returncode}")
    print("标准输出：")
    print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
    print("标准错误：")
    print(result.stderr, end="" if result.stderr.endswith("\n") else "\n")
    if result.returncode:
        raise RuntimeError(
            f"命令失败：{rendered}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _line_number(source: Path, fragment: str) -> int:
    matches = [
        number
        for number, line in enumerate(
            source.read_text(encoding="utf-8").splitlines(), 1
        )
        if fragment in line
    ]
    if len(matches) != 1:
        raise AssertionError(
            f"预期在 {source} 中唯一找到 {fragment!r}，实际行号：{matches!r}"
        )
    return matches[0]


def _call_line_number(source: Path, caller: str, fragment: str) -> int:
    source_lines = source.read_text(encoding="utf-8").splitlines()
    module = ast.parse("\n".join(source_lines), filename=str(source))
    definitions = [
        node
        for node in ast.walk(module)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == caller
    ]
    if len(definitions) != 1:
        raise AssertionError(
            f"预期在 {source} 中唯一找到函数 {caller!r}，实际定义数：{len(definitions)}"
        )
    definition = definitions[0]
    matches = [
        number
        for number in range(definition.lineno, definition.end_lineno + 1)
        if fragment in source_lines[number - 1]
    ]
    if len(matches) != 1:
        raise AssertionError(
            f"预期在 {source} 的函数 {caller!r} 中唯一找到 {fragment!r}，"
            f"实际行号：{matches!r}"
        )
    return matches[0]


def _assert_call(
    output: str,
    project: Path,
    *,
    path: str,
    caller: str,
    fragment: str,
) -> None:
    source = project / path
    module = ".".join(Path(path).with_suffix("").parts)
    definition_line = _line_number(source, f"def {caller}(")
    call_line = _call_line_number(source, caller, fragment)
    expected = (
        f"{module}.{caller}（{path}:{definition_line}）",
        f"调用位置：{path}:{call_line}",
        f"调用语句：{fragment.removeprefix('return ')}",
    )
    missing = [item for item in expected if item not in output]
    if missing:
        raise AssertionError(f"调用者或精确源码位置不匹配，缺少 {missing!r}\n{output}")


def _assert_absent(output: str, *callers: str) -> None:
    present = [caller for caller in callers if caller in output]
    if present:
        raise AssertionError(f"不应静态命中的调用者出现在报告中：{present!r}\n{output}")


def main() -> int:
    temporary_parent = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
    temporary_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="atlas-direct-callers-", dir=temporary_parent
    ) as temporary:
        root = Path(temporary)
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        environment.pop("PYTHONHOME", None)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["PYTHONNOUSERSITE"] = "1"
        environment["PIP_CACHE_DIR"] = str(root / "pip-cache")
        for variable in ("TMPDIR", "TEMP", "TMP"):
            environment[variable] = str(root)

        distribution = root / "wheelhouse"
        _run(
            ["uv", "build", "--out-dir", str(distribution)],
            cwd=REPOSITORY,
            environment=environment,
        )
        wheels = sorted(distribution.glob("codebase_atlas-*.whl"))
        if len(wheels) != 1:
            raise AssertionError(f"预期构建一个 wheel，实际找到：{wheels!r}")

        virtual_environment = root / "venv"
        _run(
            [sys.executable, "-m", "venv", str(virtual_environment)],
            cwd=root,
            environment=environment,
        )
        scripts = virtual_environment / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        atlas = scripts / ("atlas.exe" if os.name == "nt" else "atlas")
        _run(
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
            cwd=root,
            environment=environment,
        )
        if not atlas.is_file():
            raise AssertionError(f"安装后没有生成正式 atlas CLI 入口：{atlas}")

        project = root / "sample-project"
        shutil.copytree(FIXTURE_PACKAGE, project / "direct_caller_demo")
        query = [
            str(atlas),
            "direct-callers",
            str(project),
            "--symbol",
            TARGET,
        ]
        output = _run(query, cwd=root, environment=environment).stdout

        target_path = "direct_caller_demo/pricing.py"
        target_source = project / target_path
        target_line = _line_number(target_source, "def target(")
        if f"目标位置：{target_path}:{target_line}" not in output:
            raise AssertionError(
                f"目标文件或定义行号不匹配：{target_path}:{target_line}\n{output}"
            )
        if "展开深度：1（直接调用者为第 1 层）" not in output:
            raise AssertionError(f"报告未说明只展开直接调用者：\n{output}")

        for path, caller, fragment in (
            (target_path, "same_module_caller", "return target(value)"),
            (
                "direct_caller_demo/alias_callers.py",
                "imported_alias_caller",
                "return renamed_target(value)",
            ),
            (
                "direct_caller_demo/alias_callers.py",
                "module_alias_caller",
                "return pricing_module.target(value)",
            ),
        ):
            _assert_call(
                output,
                project,
                path=path,
                caller=caller,
                fragment=fragment,
            )

        _assert_absent(
            output,
            "unrelated_same_name_caller",
            "locally_shadowed_caller",
            "star_import_caller",
            "comment_and_string_decoy",
        )

        dynamic_fragment = "return callback(value)"
        dynamic_line = _line_number(target_source, dynamic_fragment)
        dynamic_call = f"direct_caller_demo.pricing.target → callback（{target_path}:{dynamic_line}）"
        for expected in (
            dynamic_call,
            "动态调用或外部调用，无法静态解析",
            f"调用语句：{dynamic_fragment.removeprefix('return ')}",
            "所选函数内部的动态或未解析调用（不作为调用者计入调用链）：",
        ):
            if expected not in output:
                raise AssertionError(f"动态边界说明缺少 {expected!r}\n{output}")

        print(
            "验证通过：目标位置、直接调用者、调用点源码、导入别名、"
            "同名隔离、遮蔽／星号导入／注释字符串排除和动态边界均正确。"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
