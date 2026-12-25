"""Counting only: when will the tablets in hand run out?

This module never decides a dose. It takes the pattern a doctor already
prescribed (for example ``1-0-1``) and the tablets physically in hand,
then simulates day by day with exact fractions so half-tablets and
alternate-day doses do not drift the way float division does.
"""
from __future__ import annotations

import calendar
import csv
import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path

WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
SLOT_NAMES = ["morning", "afternoon", "evening", "night"]


def parse_fraction(text: str, what: str) -> Fraction:
    text = (text or "").strip()
    if not text:
        raise ValueError(f"{what} is empty")
    try:
        # Fraction accepts "1/2", "0.5", "2" exactly.
        value = Fraction(text)
    except (ValueError, ZeroDivisionError):
        raise ValueError(f"{what} {text!r} is not a number like 1, 0.5 or 1/2") from None
    if value < 0:
        raise ValueError(f"{what} cannot be negative: {text!r}")
    return value


def parse_pattern(text: str) -> tuple[Fraction, ...]:
    """'1-0-1' -> (1, 0, 1); '1/2-0-1/2' -> (1/2, 0, 1/2)."""
    parts = [p.strip() for p in (text or "").strip().split("-")]
    if not (1 <= len(parts) <= 4) or any(p == "" for p in parts):
        raise ValueError(
            f"pattern {text!r} should look like 1-0-1 (morning-afternoon-night)"
        )
    slots = tuple(parse_fraction(p, "pattern dose") for p in parts)
    if sum(slots) == 0:
        raise ValueError(f"pattern {text!r} is all zeros - nothing is taken")
    return slots


def parse_schedule(text: str) -> tuple[str, frozenset[int]]:
    """Return (kind, weekdays). Kinds: daily, alternate, weekdays."""
    t = (text or "daily").strip().lower()
    if t in ("", "daily", "everyday", "every day"):
        return "daily", frozenset(range(7))
    if t in ("alternate", "alternate day", "every other day", "ek din chhod ke"):
        return "alternate", frozenset()
    days = set()
    for token in t.replace("/", ",").replace(" ", ",").split(","):
        token = token.strip()[:3]
        if not token:
            continue
        if token not in WEEKDAYS:
            raise ValueError(
                f"schedule {text!r}: use daily, alternate, or days like Mon,Wed,Fri"
            )
        days.add(WEEKDAYS[token])
    if not days:
        raise ValueError(f"schedule {text!r} names no days")
    return "weekdays", frozenset(days)


def parse_expiry(text: str) -> date | None:
    """Strip expiry is printed as MM/YYYY; usable through that month's end."""
    t = (text or "").strip()
    if not t:
        return None
    for sep in ("/", "-"):
        if sep in t:
            a, b = [p.strip() for p in t.split(sep, 1)]
            break
    else:
        raise ValueError(f"expiry {text!r} should look like 08/2027")
    # Accept MM/YYYY and YYYY-MM.
    if len(a) == 4:
        year, month = int(a), int(b)
    else:
        month, year = int(a), int(b)
        if year < 100:
            year += 2000
    if not (1 <= month <= 12 and 2000 <= year <= 2100):
        raise ValueError(f"expiry {text!r} is not a real month/year")
    return date(year, month, calendar.monthrange(year, month)[1])


def parse_money(text: str) -> Decimal | None:
    t = (text or "").strip().replace("₹", "").replace(",", "").removesuffix("/-").strip()
    if not t:
        return None
    try:
        value = Decimal(t)
    except InvalidOperation:
        raise ValueError(f"price {text!r} is not a number") from None
    if value < 0:
        raise ValueError("price cannot be negative")
    return value


@dataclass
class Medicine:
    person: str
    name: str
    tablets: Fraction
    pattern: tuple[Fraction, ...]
    strip_size: int = 10
    price: Decimal | None = None
    expiry: date | None = None
    schedule_kind: str = "daily"
    weekdays: frozenset[int] = field(default_factory=lambda: frozenset(range(7)))
    taken_today: int = 0  # nonzero slots already taken on the start date

    def is_dose_day(self, day: date, start: date) -> bool:
        if self.schedule_kind == "daily":
            return True
        if self.schedule_kind == "alternate":
            return (day - start).days % 2 == 0
        return day.weekday() in self.weekdays

    def slots_on(self, day: date, start: date) -> list[Fraction]:
        if not self.is_dose_day(day, start):
            return []
        slots = [s for s in self.pattern if s > 0]
        if day == start and self.taken_today:
            slots = slots[self.taken_today:]
        return slots

    def needed_between(self, start: date, end_exclusive: date) -> Fraction:
        total = Fraction(0)
        day = start
        while day < end_exclusive:
            total += sum(self.slots_on(day, start))
            day += timedelta(days=1)
        return total


@dataclass
class Plan:
    medicine: Medicine
    start: date
    last_full_dose: date | None
    run_out: date  # first date a prescribed slot cannot be fully taken
    full_days: int  # whole calendar days fully covered from start
    reorder_by: date
    order_now: bool
    strips_for_horizon: int
    horizon_days: int
    cost_for_horizon: Decimal | None
    leftover_at_horizon: Fraction
    warnings: list[str] = field(default_factory=list)


def plan_medicine(med: Medicine, start: date, buffer_days: int = 7,
                  horizon_days: int = 30) -> Plan:
    if buffer_days < 0 or horizon_days <= 0:
        raise ValueError("buffer cannot be negative and horizon must be positive")
    stock = med.tablets
    last_full: date | None = None
    run_out: date | None = None
    full_days = 0
    # Simulate at most ~10 years; a stock that big is a data-entry error
    # worth surfacing rather than looping forever.
    for offset in range(3660):
        day = start + timedelta(days=offset)
        slots = med.slots_on(day, start)
        day_ok = True
        for slot in slots:
            if stock >= slot:
                stock -= slot
                last_full = day
            else:
                run_out = day
                day_ok = False
                break
        if run_out is not None:
            break
        if day_ok:
            full_days += 1
    if run_out is None:
        raise ValueError(
            f"{med.name}: tablets in hand cover over 10 years - check the count"
        )
    reorder_by = run_out - timedelta(days=buffer_days)
    horizon_end = start + timedelta(days=horizon_days)
    needed = med.needed_between(start, horizon_end)
    shortfall = needed - med.tablets
    strips = 0 if shortfall <= 0 else math.ceil(shortfall / med.strip_size)
    leftover = med.tablets + strips * med.strip_size - needed
    cost = (med.price * strips) if med.price is not None else None

    warnings: list[str] = []
    if med.tablets == 0:
        warnings.append("No tablets in hand - already out of stock.")
    if reorder_by <= start:
        warnings.append(
            f"Reorder date ({reorder_by.isoformat()}) has arrived - buy now, "
            f"stock runs out {run_out.isoformat()}."
        )
    if med.expiry is not None:
        if med.expiry < start:
            warnings.append(
                f"Strip expiry {med.expiry.strftime('%m/%Y')} has passed - "
                "ask the chemist/doctor, do not rely on this stock."
            )
        elif last_full is not None and med.expiry < run_out:
            # Stock would still remain when the strip expires.
            used_by_expiry = med.needed_between(start, med.expiry + timedelta(days=1))
            wasted = med.tablets - used_by_expiry
            if wasted > 0:
                warnings.append(
                    f"Strip expires {med.expiry.strftime('%m/%Y')} before it "
                    f"finishes - about {fmt_frac(wasted)} tablet(s) may go to waste."
                )
    if med.taken_today and not med.is_dose_day(start, start):
        warnings.append("taken_today was set but today is not a dose day - check it.")
    return Plan(med, start, last_full, run_out, full_days, reorder_by,
                reorder_by <= start, strips, horizon_days, cost, leftover, warnings)


def fmt_frac(value: Fraction) -> str:
    if value.denominator == 1:
        return str(value.numerator)
    whole, rem = divmod(value.numerator, value.denominator)
    if whole:
        return f"{whole} {rem}/{value.denominator}"
    return f"{value.numerator}/{value.denominator}"


def load_csv(path: str | Path) -> tuple[list[Medicine], list[str]]:
    """Load medicines; return (medicines, row warnings). Bad rows raise."""
    warnings: list[str] = []
    medicines: list[Medicine] = []
    seen: set[tuple[str, str]] = set()
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise ValueError("the file is empty - it needs a header row")
        fields = {f.strip().lower(): f for f in reader.fieldnames if f}
        for required in ("medicine", "tablets_in_hand", "pattern"):
            if required not in fields:
                raise ValueError(
                    f"missing column {required!r}; header should include "
                    "person,medicine,tablets_in_hand,pattern,strip_size,"
                    "price_per_strip,expiry,schedule,taken_today"
                )

        def get(row, key, default=""):
            col = fields.get(key)
            return (row.get(col) or default).strip() if col else default

        for lineno, row in enumerate(reader, start=2):
            name = get(row, "medicine")
            if not name:
                continue
            try:
                person = get(row, "person", "Family") or "Family"
                tablets = parse_fraction(get(row, "tablets_in_hand"), "tablets_in_hand")
                pattern = parse_pattern(get(row, "pattern"))
                strip_raw = get(row, "strip_size", "10") or "10"
                strip_size = int(Fraction(strip_raw))
                if strip_size <= 0:
                    raise ValueError("strip_size must be at least 1")
                kind, weekdays = parse_schedule(get(row, "schedule", "daily"))
                taken_raw = get(row, "taken_today", "0") or "0"
                taken = int(taken_raw)
                nonzero = sum(1 for s in pattern if s > 0)
                if not (0 <= taken <= nonzero):
                    raise ValueError(
                        f"taken_today must be between 0 and {nonzero} for this pattern"
                    )
                med = Medicine(
                    person=person, name=name, tablets=tablets, pattern=pattern,
                    strip_size=strip_size,
                    price=parse_money(get(row, "price_per_strip")),
                    expiry=parse_expiry(get(row, "expiry")),
                    schedule_kind=kind, weekdays=weekdays, taken_today=taken,
                )
            except ValueError as exc:
                raise ValueError(f"line {lineno} ({name}): {exc}") from None
            key = (person.lower(), name.lower())
            if key in seen:
                warnings.append(
                    f"line {lineno}: {person} / {name} appears twice - "
                    "both rows counted separately; merge them if it is one strip stock."
                )
            seen.add(key)
            medicines.append(med)
    if not medicines:
        raise ValueError("no medicine rows found in the file")
    return medicines, warnings
