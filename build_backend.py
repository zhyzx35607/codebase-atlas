"""Minimal dependency-free PEP 517 backend for Codebase Atlas."""

from __future__ import annotations

import base64
import hashlib
import io
import os
import tarfile
import zipfile
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST_NAME = "codebase_atlas"
WHEEL_TAG = "py3-none-any"


def _project_metadata() -> dict[str, object]:
    try:
        import tomllib
    except ModuleNotFoundError:
        return {
            "name": "codebase-atlas",
            "version": "1.0.0",
            "description": "A local Python code explorer for symbols, imports, references, and change impact",
            "readme": "README.md",
            "requires-python": ">=3.10",
            "license": {"text": "MIT"},
            "authors": [{"name": "codebase-atlas contributors"}],
            "dependencies": ["tomli>=2; python_version < '3.11'"],
        }
    with (ROOT / "pyproject.toml").open("rb") as project_file:
        return tomllib.load(project_file)["project"]


def _metadata_text() -> str:
    project = _project_metadata()
    name = str(project["name"])
    version = str(project["version"])
    lines = [
        "Metadata-Version: 2.3",
        f"Name: {name}",
        f"Version: {version}",
        f"Summary: {project['description']}",
        "Author: codebase-atlas contributors",
        "License: MIT",
        "License-File: LICENSE",
        f"Requires-Python: {project['requires-python']}",
        "Requires-Dist: tomli>=2; python_version < '3.11'",
        "Description-Content-Type: text/markdown",
        "",
    ]
    readme = ROOT / str(project["readme"])
    return "\n".join(lines) + readme.read_text(encoding="utf-8")


def _dist_info() -> str:
    project = _project_metadata()
    return f"{DIST_NAME}-{project['version']}.dist-info"


def _wheel_metadata(*, editable: bool = False) -> bytes:
    generator = "codebase-atlas-build-backend"
    return (
        "Wheel-Version: 1.0\n"
        f"Generator: {generator}\n"
        "Root-Is-Purelib: true\n"
        f"Tag: {WHEEL_TAG}\n"
    ).encode()


def _entry_points() -> bytes:
    return (
        b"[console_scripts]\n"
        b"atlas = codebase_atlas.entrypoint:main\n"
        b"codebase-atlas = codebase_atlas.entrypoint:main\n"
    )


def _package_files() -> Iterable[tuple[str, Path]]:
    for package_root, archive_root in (
        (ROOT / "src" / "codebase_atlas", "codebase_atlas"),
        (ROOT / "atlas", "atlas"),
    ):
        for source in sorted(package_root.rglob("*")):
            if source.is_file() and not any(
                part == "__pycache__" or part.endswith(".pyc")
                for part in source.relative_to(package_root).parts
            ):
                yield (
                    f"{archive_root}/{source.relative_to(package_root).as_posix()}",
                    source,
                )


def _wheel_files(*, editable: bool) -> dict[str, bytes | Path]:
    files: dict[str, bytes | Path] = {}
    if not editable:
        files.update(
            {archive_path: source for archive_path, source in _package_files()}
        )
    info = _dist_info()
    files[f"{info}/METADATA"] = _metadata_text().encode("utf-8")
    files[f"{info}/WHEEL"] = _wheel_metadata(editable=editable)
    files[f"{info}/entry_points.txt"] = _entry_points()
    files[f"{info}/licenses/LICENSE"] = ROOT / "LICENSE"
    if editable:
        files[f"__editable__.{DIST_NAME}.pth"] = (
            f"{ROOT / 'src'}{os.linesep}{ROOT}{os.linesep}".encode()
        )
    return files


def _read_file(value: bytes | Path) -> bytes:
    return value if isinstance(value, bytes) else value.read_bytes()


def _record_line(path: str, content: bytes) -> str:
    digest = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).rstrip(b"=")
    return f"{path},sha256={digest.decode('ascii')},{len(content)}"


def _wheel_bytes(*, editable: bool) -> dict[str, bytes]:
    files = {
        path: _read_file(value)
        for path, value in _wheel_files(editable=editable).items()
    }
    info = _dist_info()
    record_path = f"{info}/RECORD"
    record = (
        "\n".join(
            [_record_line(path, content) for path, content in sorted(files.items())]
            + [f"{record_path},,"]
        )
        + "\n"
    )
    files[record_path] = record.encode("utf-8")
    return files


def _write_wheel(wheel_directory: str | os.PathLike[str], *, editable: bool) -> str:
    project = _project_metadata()
    filename = f"{DIST_NAME}-{project['version']}-{WHEEL_TAG}.whl"
    destination = Path(wheel_directory)
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / filename
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in sorted(_wheel_bytes(editable=editable).items()):
            entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, content)
    return filename


def _sdist_files() -> Iterable[tuple[str, Path | bytes]]:
    root = f"{DIST_NAME}-{_project_metadata()['version']}"
    for relative in ("pyproject.toml", "README.md", "LICENSE", "build_backend.py"):
        yield f"{root}/{relative}", ROOT / relative
    yield f"{root}/PKG-INFO", _metadata_text().encode("utf-8")
    for archive_path, source in _package_files():
        if archive_path.startswith("codebase_atlas/"):
            archive_path = f"src/{archive_path}"
        yield f"{root}/{archive_path}", source


def _write_sdist(sdist_directory: str | os.PathLike[str]) -> str:
    project = _project_metadata()
    filename = f"{DIST_NAME}-{project['version']}.tar.gz"
    destination = Path(sdist_directory)
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / filename
    with tarfile.open(path, "w:gz", format=tarfile.PAX_FORMAT) as archive:
        for name, value in sorted(_sdist_files(), key=lambda item: item[0]):
            content = _read_file(value) if isinstance(value, Path) else value
            entry = tarfile.TarInfo(name)
            entry.size = len(content)
            entry.mode = 0o644
            entry.mtime = 0
            archive.addfile(entry, io.BytesIO(content))
    return filename


def _write_metadata(metadata_directory: str | os.PathLike[str]) -> str:
    destination = Path(metadata_directory) / _dist_info()
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "METADATA").write_bytes(_metadata_text().encode("utf-8"))
    (destination / "WHEEL").write_bytes(_wheel_metadata())
    (destination / "entry_points.txt").write_bytes(_entry_points())
    return destination.name


def get_requires_for_build_sdist(config_settings=None) -> list[str]:
    return []


def get_requires_for_build_wheel(config_settings=None) -> list[str]:
    return []


def get_requires_for_build_editable(config_settings=None) -> list[str]:
    return []


def prepare_metadata_for_build_wheel(metadata_directory, config_settings=None) -> str:
    return _write_metadata(metadata_directory)


def prepare_metadata_for_build_editable(
    metadata_directory, config_settings=None
) -> str:
    return _write_metadata(metadata_directory)


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None) -> str:
    return _write_wheel(wheel_directory, editable=False)


def build_editable(
    wheel_directory, config_settings=None, metadata_directory=None
) -> str:
    return _write_wheel(wheel_directory, editable=True)


def build_sdist(sdist_directory, config_settings=None) -> str:
    return _write_sdist(sdist_directory)
