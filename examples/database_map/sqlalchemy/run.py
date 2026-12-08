from models import Base
from sqlalchemy import create_engine
from sqlalchemy.orm import configure_mappers

if __name__ == "__main__":
    configure_mappers()
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    print("Created the example schema in an in-memory SQLite database.")
