"""Data access for the baseline. It never commits."""

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models.baseline_models import BaselineFile, BaselineSeal
from src.utils.clock import utcnow


def list_files(session: Session) -> list[BaselineFile]:
    return list(session.scalars(select(BaselineFile).order_by(BaselineFile.path)))


def add_file(session: Session, file: BaselineFile) -> None:
    session.add(file)


def delete_files(session: Session, files: Iterable[BaselineFile]) -> None:
    for file in files:
        session.delete(file)


def get_seal(session: Session) -> BaselineSeal | None:
    return session.get(BaselineSeal, 1)


def save_seal(session: Session, revision: int, mac: str) -> None:
    session.merge(BaselineSeal(id=1, revision=revision, mac=mac, sealed_at=utcnow()))
