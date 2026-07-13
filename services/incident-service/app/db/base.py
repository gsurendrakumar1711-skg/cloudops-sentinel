from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase


INCIDENT_SCHEMA = "incident_management"


class Base(DeclarativeBase):
    metadata = MetaData(schema=INCIDENT_SCHEMA)
