import os

from sqlalchemy import Boolean, Column, Date, DateTime, Integer, String, Text, create_engine, func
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
