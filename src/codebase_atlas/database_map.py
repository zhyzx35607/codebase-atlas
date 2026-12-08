from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_SKIP_DIRECTORIES = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "migrations",
    "node_modules",
    "venv",
}


@dataclass
class _Source:
    path: str
    module: str
    tree: ast.Module
    modules: dict[str, str]
    names: dict[str, str]
    sqlalchemy_bases: set[str]


@dataclass
class _Model:
    id: str
    name: str
    framework: str
    table: str | None
    path: str
    lineno: int
    source: _Source
    node: ast.ClassDef
    columns: list[dict[str, Any]]
    relationships: list[dict[str, Any]]


def _module_name(path: Path) -> str:
    parts = list(path.with_suffix("").parts)
    if parts and parts[0] == "src":
        parts.pop(0)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _attribute(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _attribute(node.value)
        return f"{prefix}.{node.attr}" if prefix else None
    return None


def _source_context(tree: ast.Module, module: str, path: str) -> _Source:
    modules: dict[str, str] = {}
    names: dict[str, str] = {}
    sqlalchemy_bases: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules[alias.asname or alias.name.split(".")[0]] = (
                    alias.name if alias.asname else alias.name.split(".")[0]
                )
        elif isinstance(node, ast.ImportFrom):
            imported_module = node.module or ""
            if node.level:
                package_parts = module.split(".")[:-1]
                prefix = package_parts[: max(0, len(package_parts) - node.level + 1)]
                if imported_module:
                    prefix.extend(imported_module.split("."))
                imported_module = ".".join(prefix)
            for alias in node.names:
                local_name = alias.asname or alias.name
                canonical = f"{imported_module}.{alias.name}".strip(".")
                names[local_name] = canonical
                if canonical == "sqlalchemy.orm.DeclarativeBase":
                    sqlalchemy_bases.add(local_name)

    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            value = node.value
            if not isinstance(value, ast.Call):
                continue
            call_name = _resolve_name(value.func, modules, names)
            if call_name and call_name.endswith("declarative_base"):
                for target in targets:
                    if isinstance(target, ast.Name):
                        sqlalchemy_bases.add(target.id)
            elif call_name and call_name.endswith("SQLAlchemy"):
                for target in targets:
                    if isinstance(target, ast.Name):
                        names[target.id] = call_name

    return _Source(path, module, tree, modules, names, sqlalchemy_bases)


def _resolve_name(
    node: ast.AST, modules: dict[str, str], names: dict[str, str]
) -> str | None:
    expression = _attribute(node)
    if not expression:
        return None
    if expression in names:
        return names[expression]
    first, dot, rest = expression.partition(".")
    if first in names:
        return names[first] + (dot + rest if dot else "")
    if first in modules:
        return modules[first] + (dot + rest if dot else "")
    return expression


def _tail(expression: str | None) -> str | None:
    return expression.rsplit(".", 1)[-1] if expression else None


def _base_matches_django(source: _Source, base: ast.expr) -> bool:
    name = _resolve_name(base, source.modules, source.names)
    return name == "django.db.models.Model"


def _base_matches_sqlalchemy(source: _Source, base: ast.expr) -> bool:
    name = _resolve_name(base, source.modules, source.names)
    if name in {
        "sqlalchemy.orm.DeclarativeBase",
        "sqlalchemy.ext.declarative.DeclarativeBase",
    }:
        return True
    if isinstance(base, ast.Name) and base.id in source.sqlalchemy_bases:
        return True
    return name in {"flask_sqlalchemy.SQLAlchemy.Model", "flask_sqlalchemy.Model"}


def _class_frameworks(sources: list[_Source]) -> dict[str, str]:
    classes: dict[str, tuple[_Source, ast.ClassDef]] = {}
    for source in sources:
        for node in ast.walk(source.tree):
            if isinstance(node, ast.ClassDef):
                classes[f"{source.module}.{node.name}"] = (source, node)

    frameworks: dict[str, str] = {}
    changed = True
    while changed:
        changed = False
        for class_id, (source, node) in classes.items():
            if class_id in frameworks:
                continue
            framework = None
            for base in node.bases:
                if _base_matches_django(source, base):
                    framework = "django"
                    break
                if _base_matches_sqlalchemy(source, base):
                    framework = "sqlalchemy"
                    break
                expression = _resolve_name(base, source.modules, source.names)
                if expression and expression in frameworks:
                    framework = frameworks[expression]
                    break
                if isinstance(base, ast.Name):
                    candidates = [
                        found_framework
                        for found_id, found_framework in frameworks.items()
                        if found_id.rsplit(".", 1)[-1] == base.id
                    ]
                    if len(set(candidates)) == 1 and candidates:
                        framework = candidates[0]
                        break
            if framework:
                frameworks[class_id] = framework
                frameworks.setdefault(node.name, framework)
                changed = True
    return frameworks


def _literal(node: ast.AST | None) -> Any:
    if node is None:
        return None
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError):
        return None


def _keyword(node: ast.Call, name: str) -> ast.AST | None:
    for keyword in node.keywords:
        if keyword.arg == name:
            return keyword.value
    return None


def _call(node: ast.AST) -> ast.Call | None:
    return node if isinstance(node, ast.Call) else None


def _expr_type(node: ast.AST | None, source: _Source) -> str | None:
    if node is None:
        return None
    if isinstance(node, ast.Subscript):
        return _expr_type(node.slice, source)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        left = _expr_type(node.left, source)
        right = _expr_type(node.right, source)
        return f"{left} | {right}" if left and right else left or right
    call = _call(node)
    expression = _attribute(call.func if call else node)
    if expression:
        resolved = _resolve_name(
            call.func if call else node, source.modules, source.names
        )
        return _tail(resolved) or _tail(expression)
    return None


def _annotation_type(annotation: ast.AST | None, source: _Source) -> str | None:
    if not isinstance(annotation, ast.Subscript):
        return _expr_type(annotation, source)
    outer = _tail(_resolve_name(annotation.value, source.modules, source.names))
    if outer in {"Mapped", "Annotated", "Optional", "list", "List"}:
        inner = annotation.slice
        if (
            outer in {"Mapped", "Annotated"}
            and isinstance(inner, ast.Tuple)
            and inner.elts
        ):
            inner = inner.elts[0]
        if outer == "Annotated" and isinstance(inner, ast.Subscript):
            inner = inner.slice
        return _annotation_type(inner, source)
    return _expr_type(annotation, source)


def _annotation_target(annotation: ast.AST | None) -> str | None:
    if isinstance(annotation, ast.Subscript):
        value = annotation.slice
        if isinstance(value, ast.Tuple) and value.elts:
            value = value.elts[0]
        return _annotation_target(value)
    if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
        return annotation.value
    if isinstance(annotation, (ast.Name, ast.Attribute)):
        return _attribute(annotation)
    return None


def _is_optional(annotation: ast.AST | None) -> bool | None:
    if isinstance(annotation, ast.Subscript):
        name = _attribute(annotation.value)
        if name and name.endswith("Optional"):
            return True
        value = annotation.slice
        if isinstance(value, ast.BinOp) and isinstance(value.op, ast.BitOr):
            return any(
                _attribute(part) == "None"
                or isinstance(part, ast.Constant)
                and part.value is None
                for part in (value.left, value.right)
            )
        if name and name.endswith("Mapped"):
            return _is_optional(value)
    if isinstance(annotation, ast.BinOp) and isinstance(annotation.op, ast.BitOr):
        return any(
            _attribute(part) == "None"
            or isinstance(part, ast.Constant)
            and part.value is None
            for part in (annotation.left, annotation.right)
        )
    return None


def _table_name(node: ast.ClassDef, source: _Source, framework: str) -> str | None:
    if framework == "sqlalchemy":
        for statement in node.body:
            if isinstance(statement, (ast.Assign, ast.AnnAssign)):
                targets = (
                    statement.targets
                    if isinstance(statement, ast.Assign)
                    else [statement.target]
                )
                if any(
                    isinstance(target, ast.Name) and target.id == "__tablename__"
                    for target in targets
                ):
                    value = _literal(statement.value)
                    return value if isinstance(value, str) else None
        return None

    for statement in node.body:
        if not isinstance(statement, ast.ClassDef) or statement.name != "Meta":
            continue
        for item in statement.body:
            if isinstance(item, (ast.Assign, ast.AnnAssign)):
                targets = (
                    item.targets if isinstance(item, ast.Assign) else [item.target]
                )
                if any(
                    isinstance(target, ast.Name) and target.id == "db_table"
                    for target in targets
                ):
                    value = _literal(item.value)
                    return value if isinstance(value, str) else None
    module_parts = source.module.split(".")
    app = (
        module_parts[-2]
        if module_parts
        and module_parts[-1] in {"models", "model"}
        and len(module_parts) > 1
        else module_parts[-1]
    )
    return f"{app.lower()}_{_snake_case(node.name)}"


def _snake_case(value: str) -> str:
    value = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", value)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", value).lower()


def _foreign_key_call(node: ast.AST, source: _Source) -> ast.Call | None:
    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        resolved = _resolve_name(child.func, source.modules, source.names)
        tail = _tail(resolved)
        if tail == "ForeignKey":
            return child
    return None


def _foreign_target(call: ast.Call | None) -> tuple[str | None, bool]:
    if call is None:
        return None, False
    value_node = call.args[0] if call.args else _keyword(call, "to")
    value = _literal(value_node)
    if isinstance(value, str):
        return value, False
    expression = _attribute(value_node) if value_node is not None else None
    return (expression, False) if expression else (None, value_node is not None)


def _column_name(
    field_name: str,
    call: ast.Call | None,
    framework: str,
    foreign_key: str | None,
) -> str:
    db_column = _literal(_keyword(call, "db_column")) if call else None
    if isinstance(db_column, str):
        return db_column
    if framework == "django" and foreign_key:
        return f"{field_name}_id"
    return field_name


def _resolve_target(
    target: str | None,
    models: list[_Model],
) -> _Model | None:
    if not target:
        return None
    normalized = target.strip().strip("'").strip('"')
    by_table = [model for model in models if model.table == normalized.split(".", 1)[0]]
    if len(by_table) == 1:
        return by_table[0]
    class_name = normalized.rsplit(".", 1)[-1]
    by_name = [model for model in models if model.name == class_name]
    if len(by_name) == 1:
        return by_name[0]
    by_qualified = [
        model
        for model in models
        if f"{model.source.module}.{model.name}" == normalized
        or f"{model.source.module}.{model.name}".endswith("." + normalized)
    ]
    return by_qualified[0] if len(by_qualified) == 1 else None


def _relationship_target(
    node: ast.Call, source: _Source, models: list[_Model]
) -> tuple[str | None, bool]:
    if node.args:
        first = node.args[0]
        literal = _literal(first)
        if isinstance(literal, str):
            return literal, False
        expression = _resolve_name(first, source.modules, source.names)
        if expression:
            target = _resolve_target(expression, models)
            if target:
                return target.name, False
        return expression, True
    return None, True


def _field_call(node: ast.AST, source: _Source) -> ast.Call | None:
    call = _call(node)
    if call is None:
        return None
    name = _tail(_resolve_name(call.func, source.modules, source.names))
    if name in {"Column", "mapped_column"}:
        return call
    if name == "ForeignKey" or name and name.endswith("Field"):
        return call
    return None


def _column_type(
    call: ast.Call | None, annotation: ast.AST | None, source: _Source
) -> str | None:
    if call:
        name = _tail(_resolve_name(call.func, source.modules, source.names))
        if name not in {"Column", "mapped_column"} and name and name.endswith("Field"):
            return name
        for argument in call.args:
            if _foreign_key_call(argument, source):
                continue
            type_name = _expr_type(argument, source)
            if type_name and type_name not in {
                "ForeignKey",
                "Index",
                "UniqueConstraint",
            }:
                return type_name
    return _annotation_type(annotation, source)


def _explicit_bool(value: ast.AST | None) -> bool | None:
    literal = _literal(value)
    return literal if isinstance(literal, bool) else None


def _field_records(model: _Model, all_models: list[_Model]) -> None:
    source = model.source
    fields: list[tuple[str, ast.AST | None, ast.AST | None, int]] = []
    for statement in model.node.body:
        if isinstance(statement, (ast.Assign, ast.AnnAssign)):
            targets = (
                statement.targets
                if isinstance(statement, ast.Assign)
                else [statement.target]
            )
            target_name = next(
                (target.id for target in targets if isinstance(target, ast.Name)), None
            )
            if not target_name:
                continue
            annotation = (
                statement.annotation if isinstance(statement, ast.AnnAssign) else None
            )
            fields.append((target_name, statement.value, annotation, statement.lineno))

    has_primary_key = False
    for field_name, value, annotation, line in fields:
        relationship_call = None
        if model.framework == "sqlalchemy" and value is not None:
            relationship_call = next(
                (
                    item
                    for item in ast.walk(value)
                    if isinstance(item, ast.Call)
                    and _tail(_resolve_name(item.func, source.modules, source.names))
                    == "relationship"
                ),
                None,
            )
        if relationship_call:
            target, dynamic = _relationship_target(
                relationship_call, source, all_models
            )
            if dynamic and not target:
                target = _annotation_target(annotation)
                dynamic = target is None
            resolved_model = _resolve_target(target, all_models)
            model.relationships.append(
                {
                    "name": field_name,
                    "target": target,
                    "to": resolved_model.id if resolved_model else None,
                    "kind": "relationship",
                    "resolved": resolved_model is not None and not dynamic,
                    "dynamic": dynamic,
                    "path": model.path,
                    "lineno": line,
                }
            )
            continue

        call = _field_call(value, source) if value else None
        fk_call = _foreign_key_call(value, source) if value else None
        foreign_key, fk_dynamic = _foreign_target(fk_call)
        field_constructor = (
            _tail(_resolve_name(call.func, source.modules, source.names))
            if call
            else None
        )
        if (
            model.framework == "django"
            and field_constructor
            not in {
                "AutoField",
                "BigAutoField",
                "SmallAutoField",
                "BigIntegerField",
                "BooleanField",
                "CharField",
                "DateField",
                "DateTimeField",
                "DecimalField",
                "DurationField",
                "EmailField",
                "FileField",
                "FloatField",
                "ForeignKey",
                "ImageField",
                "IntegerField",
                "JSONField",
                "ManyToManyField",
                "OneToOneField",
                "SlugField",
                "TextField",
                "TimeField",
                "UUIDField",
            }
            and not annotation
        ):
            continue
        if model.framework == "django" and field_constructor == "ManyToManyField":
            target, dynamic = _foreign_target(_foreign_key_call(value, source))
            if target is None and isinstance(value, ast.Call) and value.args:
                literal = _literal(value.args[0])
                if isinstance(literal, str):
                    target = literal
                else:
                    target = _resolve_name(value.args[0], source.modules, source.names)
                    dynamic = True
            resolved_model = _resolve_target(target, all_models)
            model.relationships.append(
                {
                    "name": field_name,
                    "target": target,
                    "to": resolved_model.id if resolved_model else None,
                    "kind": "relationship",
                    "resolved": resolved_model is not None and not dynamic,
                    "dynamic": dynamic,
                    "path": model.path,
                    "lineno": line,
                }
            )
            continue
        primary_value = _explicit_bool(_keyword(call, "primary_key")) if call else None
        primary_key = primary_value is True
        has_primary_key = has_primary_key or primary_key
        if model.framework == "django":
            nullable_node = _keyword(call, "null") if call else None
            nullable_value = _explicit_bool(nullable_node)
            nullable: bool | None = (
                nullable_value
                if nullable_value is not None
                else None
                if nullable_node is not None
                else False
            )
            if field_constructor in {"ForeignKey", "OneToOneField"}:
                primary_key = (
                    primary_key
                    or field_constructor == "OneToOneField"
                    and primary_value is True
                )
        else:
            nullable_value = (
                _explicit_bool(_keyword(call, "nullable")) if call else None
            )
            if nullable_value is not None:
                nullable = nullable_value
            elif primary_key:
                nullable = False
            elif (
                isinstance(value, ast.Call)
                and _tail(_resolve_name(value.func, source.modules, source.names))
                == "mapped_column"
                and annotation
            ):
                nullable = bool(_is_optional(annotation))
            elif (
                isinstance(value, ast.Call)
                and _tail(_resolve_name(value.func, source.modules, source.names))
                == "Column"
            ):
                nullable = True
            else:
                nullable = None

        column_name = _column_name(field_name, call, model.framework, foreign_key)
        type_name = _column_type(call, annotation, source)
        column = {
            "name": column_name,
            "field_name": field_name,
            "type": type_name,
            "primary_key": primary_key,
            "foreign_key": foreign_key,
            "nullable": nullable,
            "path": model.path,
            "lineno": line,
        }
        model.columns.append(column)

        if foreign_key or fk_dynamic:
            resolved_model = _resolve_target(foreign_key, all_models)
            target = foreign_key
            relationship = {
                "name": field_name,
                "target": target,
                "to": resolved_model.id if resolved_model else None,
                "kind": "foreign_key",
                "resolved": resolved_model is not None and not fk_dynamic,
                "dynamic": fk_dynamic,
                "path": model.path,
                "lineno": line,
            }
            model.relationships.append(relationship)

    if model.framework == "django" and not has_primary_key:
        model.columns.insert(
            0,
            {
                "name": "id",
                "field_name": "id",
                "type": "AutoField",
                "primary_key": True,
                "foreign_key": None,
                "nullable": False,
                "path": model.path,
                "lineno": model.lineno,
                "implicit": True,
            },
        )


def extract_database_map(project_root: Path) -> dict[str, list[dict[str, Any]]]:
    """Extract supported database declarations without importing project code."""
    root = project_root.expanduser().resolve()
    sources = []
    for path in sorted(root.rglob("*.py")):
        if any(part in _SKIP_DIRECTORIES for part in path.relative_to(root).parts):
            continue
        relative_path = path.relative_to(root).as_posix()
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative_path)
        except (OSError, UnicodeDecodeError, SyntaxError):
            continue
        sources.append(
            _source_context(tree, _module_name(Path(relative_path)), relative_path)
        )

    class_frameworks = _class_frameworks(sources)
    models = []
    for source in sources:
        for node in ast.walk(source.tree):
            if not isinstance(node, ast.ClassDef):
                continue
            framework = class_frameworks.get(f"{source.module}.{node.name}")
            if framework is None:
                continue
            table = _table_name(node, source, framework)
            if (
                framework == "sqlalchemy"
                and table is None
                and any(_base_matches_sqlalchemy(source, base) for base in node.bases)
            ):
                continue
            models.append(
                _Model(
                    id=f"{source.path}:{node.lineno}",
                    name=node.name,
                    framework=framework,
                    table=table,
                    path=source.path,
                    lineno=node.lineno,
                    source=source,
                    node=node,
                    columns=[],
                    relationships=[],
                )
            )

    for model in models:
        _field_records(model, models)

    model_records = []
    relationship_records = []
    for model in sorted(models, key=lambda item: (item.path, item.lineno, item.name)):
        model_records.append(
            {
                "id": model.id,
                "name": model.name,
                "framework": model.framework,
                "table": model.table,
                "path": model.path,
                "lineno": model.lineno,
                "columns": model.columns,
                "relationships": model.relationships,
            }
        )
        for relationship in model.relationships:
            relationship_records.append({"from": model.id, **relationship})
    return {"models": model_records, "relationships": relationship_records}
