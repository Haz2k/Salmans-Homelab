import os

from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, create_engine, func
from sqlalchemy.orm import declarative_base, sessionmaker

engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine)
Base = declarative_base()


class Event(Base):
    __tablename__ = "events"
    calendar_id = Column(String, primary_key=True)
    event_id = Column(String, primary_key=True)
    title = Column(String, nullable=False)
    location = Column(String)
    starts_at = Column(DateTime(timezone=True), nullable=False, index=True)
    ends_at = Column(DateTime(timezone=True), nullable=False)
    all_day = Column(Boolean, nullable=False)


class Checkin(Base):
    __tablename__ = "checkins"
    id = Column(Integer, primary_key=True)
    week_of = Column(Date, nullable=False, index=True)  # Monday of the week
    done = Column(Text, nullable=False)
    quran = Column(Text, nullable=False)
    passed = Column(Text, nullable=False)
    rating = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Reminder(Base):
    __tablename__ = "reminders"
    id = Column(Integer, primary_key=True)
    title = Column(String, nullable=False)
    due_at = Column(DateTime)  # local wall-clock time (America/New_York)
    done = Column(Boolean, nullable=False, default=False)


class HifthEntry(Base):
    __tablename__ = "hifth_entries"
    id = Column(String, primary_key=True)  # kept from the old tracker on import
    date = Column(Date, nullable=False, index=True)
    newStatus = Column(String, nullable=False, default="")
    newNext = Column(Text, nullable=False, default="")
    wajhStatus = Column(String, nullable=False, default="")
    wajhNext = Column(Text, nullable=False, default="")
    reviewStatus = Column(String, nullable=False, default="")
    reviewNext = Column(Text, nullable=False, default="")
    comments = Column(Text, nullable=False, default="")
    deleted = Column(Boolean, nullable=False, default=False)


class LedgerReceipt(Base):
    __tablename__ = "ledger_receipts"
    id = Column(String, primary_key=True)
    filename = Column(String, nullable=False)
    file_path = Column(String, nullable=False, default="")
    sha256 = Column(String, unique=True)  # duplicate check
    old_id = Column(String, unique=True)  # id in the old Ledger, for safe re-import
    source = Column(String, nullable=False, default="web")
    merchant = Column(String)
    purchase_date = Column(Date)
    subtotal = Column(Numeric(10, 2))
    tax = Column(Numeric(10, 2))
    total = Column(Numeric(10, 2))
    status = Column(String, nullable=False, default="processing")  # processing, ready, failed
    error = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    deleted_at = Column(DateTime(timezone=True))  # trash


class LedgerItem(Base):
    __tablename__ = "ledger_items"
    id = Column(Integer, primary_key=True)
    receipt_id = Column(String, ForeignKey("ledger_receipts.id"), nullable=False, index=True)
    description = Column(String, nullable=False)
    quantity = Column(Numeric(10, 2), nullable=False, default=1)
    price = Column(Numeric(10, 2), nullable=False)
    tag = Column(String, nullable=False, default="unsure")  # business, personal, unsure
    tag_by = Column(String, nullable=False, default="rule")  # rule, learned, you
    deleted_at = Column(DateTime(timezone=True))


class LedgerWord(Base):
    __tablename__ = "ledger_words"
    __table_args__ = (UniqueConstraint("kind", "word"),)
    id = Column(Integer, primary_key=True)
    kind = Column(String, nullable=False)  # business or personal
    word = Column(String, nullable=False)


class LedgerLearned(Base):
    __tablename__ = "ledger_learned"
    norm = Column(String, primary_key=True)
    tag = Column(String, nullable=False)
