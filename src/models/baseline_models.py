"""Tables of the baseline: the recorded files and the seal that protects them."""

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, FilesystemPath
from src.utils.clock import utcnow


class BaselineFile(Base):
    __tablename__ = "baseline_files"

    path: Mapped[str] = mapped_column(FilesystemPath, primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    recorded_at: Mapped[datetime] = mapped_column(default=utcnow)


class BaselineSeal(Base):
    """HMAC of every row of `baseline_files`. There is only one."""

    __tablename__ = "baseline_seal"
    __table_args__ = (CheckConstraint("id = 1", name="ck_baseline_seal_single"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False, default=1)
    revision: Mapped[int]
    mac: Mapped[str] = mapped_column(String(64))
    sealed_at: Mapped[datetime] = mapped_column(default=utcnow)
