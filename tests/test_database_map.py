import tempfile
import unittest
from pathlib import Path

from codebase_atlas.database_map import extract_database_map


class DatabaseMapTest(unittest.TestCase):
    def test_sqlalchemy_tables_foreign_keys_and_unresolved_relationships(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            project = Path(temporary_directory)
            (project / "models.py").write_text(
                "from sqlalchemy import Column, ForeignKey, Integer\n"
                "from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship\n"
                "class Base(DeclarativeBase):\n    pass\n"
                "class Group(Base):\n"
                "    __tablename__ = 'groups'\n"
                "    id: Mapped[int] = mapped_column(primary_key=True)\n"
                "class Member(Base):\n"
                "    __tablename__ = 'people'\n"
                "    id = Column(Integer, primary_key=True)\n"
                "    group_id = Column(Integer, ForeignKey('groups.id'), nullable=False)\n"
                "    group = relationship('Group')\n"
                "    missing = relationship('Ghost')\n"
                "    dynamic = relationship(resolve_target())\n",
                encoding="utf-8",
            )

            result = extract_database_map(project)

        models = {model["name"]: model for model in result["models"]}
        self.assertEqual(set(models), {"Group", "Member"})
        self.assertEqual(models["Member"]["table"], "people")
        foreign_key = next(
            column
            for column in models["Member"]["columns"]
            if column["field_name"] == "group_id"
        )
        self.assertEqual(foreign_key["foreign_key"], "groups.id")
        self.assertFalse(foreign_key["nullable"])
        relationships = {
            item["name"]: item for item in models["Member"]["relationships"]
        }
        self.assertTrue(relationships["group"]["resolved"])
        self.assertFalse(relationships["missing"]["resolved"])
        self.assertFalse(relationships["missing"]["dynamic"])
        self.assertTrue(relationships["dynamic"]["dynamic"])

    def test_django_custom_table_and_nullable_foreign_key(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            project = Path(temporary_directory) / "catalog"
            project.mkdir()
            (project / "models.py").write_text(
                "from django.db import models\n"
                "class Category(models.Model):\n"
                "    class Meta:\n        db_table = 'catalog_categories'\n"
                "class Item(models.Model):\n"
                "    category = models.ForeignKey('Category', null=True, on_delete=models.CASCADE)\n",
                encoding="utf-8",
            )

            result = extract_database_map(project)

        models = {model["name"]: model for model in result["models"]}
        self.assertEqual(models["Category"]["table"], "catalog_categories")
        self.assertEqual(models["Item"]["columns"][0]["name"], "id")
        category = next(
            column
            for column in models["Item"]["columns"]
            if column["field_name"] == "category"
        )
        self.assertEqual(category["name"], "category_id")
        self.assertTrue(category["nullable"])
        self.assertTrue(models["Item"]["relationships"][0]["resolved"])


if __name__ == "__main__":
    unittest.main()
