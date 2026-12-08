# Database map examples

These two small projects show the declaration forms Atlas reads for SQLAlchemy
and Django. Atlas parses Python syntax without importing the project or opening
its database. Install the frameworks only when you want to run the examples.

```sh
python3 -m venv "${TMPDIR:-/tmp}/venv"
"${TMPDIR:-/tmp}/venv/bin/pip" install -r examples/database_map/requirements.txt
(cd examples/database_map/sqlalchemy && "${TMPDIR:-/tmp}/venv/bin/python" run.py)
(cd examples/database_map/django_project && "${TMPDIR:-/tmp}/venv/bin/python" manage.py check)
```

`run.py` creates the SQLAlchemy schema in an in-memory SQLite database. The
Django `check` command loads the sample app with an in-memory SQLite setting.

## SQLAlchemy declarations

Atlas recognizes model classes based on `DeclarativeBase` or a value assigned
from `declarative_base()`. Models need an explicit string `__tablename__` to
override the framework's inferred table name. Class-body fields can use
`Column(...)` or `mapped_column(...)`, including these forms:

```python
class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customer_records.id"), nullable=False
    )
    customer = relationship(Customer, back_populates="orders")
```

`primary_key` and `nullable` keyword values must be literals for Atlas to
record them. Foreign keys are recognized from a literal `ForeignKey("table.column")`.
Relationship targets are recognized when given as a class name or a string
class name, including a `Mapped[...] = relationship(...)` declaration. A
relationship target built by a function call is marked dynamic. A literal
target that does not match a known model is marked unresolved. Atlas leaves
both cases visible without evaluating the expression or guessing a target.

## Django declarations

Atlas recognizes classes inheriting from `models.Model` or an imported alias
named `Model`. Class-body fields use `models.<Field>(...)`. Atlas records
literal `primary_key`, `null`, and `db_column` options. A `ForeignKey`,
`OneToOneField`, or `ManyToManyField` with a literal model target creates a
relationship. `Meta.db_table = "..."` overrides Django's inferred table name.
When no primary key is declared, Atlas records Django's inferred `id` key.

```python
class Order(models.Model):
    id = models.BigAutoField(primary_key=True)
    customer = models.ForeignKey(
        Customer, on_delete=models.CASCADE, related_name="orders", null=False
    )

    class Meta:
        db_table = "orders"
```

String model targets resolve when they identify a model in the project. Other
expressions remain unresolved. Atlas does not import app modules, settings, or
framework packages to resolve model declarations.

## Build and export a map

After installing Codebase Atlas in the active environment, run these commands
from the repository root:

```sh
atlas database-map examples/database_map/sqlalchemy --format json --out .atlas/sqlalchemy-map.json
atlas database-map examples/database_map/django_project --format mermaid --out .atlas/django-map.mmd
atlas database-map examples/database_map/django_project --format html --out .atlas/django-map.html
atlas scan examples/database_map/sqlalchemy --out .atlas/sqlalchemy
atlas serve .atlas/sqlalchemy
```

The JSON export contains model, column, and relationship records with source
locations. Mermaid and standalone HTML exports can be attached to project
documentation. The scanned explorer adds a Database map view with entity
search and clickable source locations.
