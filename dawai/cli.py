"""Command line: one chemist trip for the whole family's medicines."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal

from .core import Medicine, Plan, fmt_frac, load_csv, plan_medicine

DISCLAIMER = (
    "Counting only - this tool never changes a dose. "
    "Follow the doctor's prescription; if a strip looks expired or a dose "
    "was missed, ask the doctor/chemist."
)


def _pattern_text(med: Medicine) -> str:
    return "-".join(fmt_frac(s) for s in med.pattern)


def _schedule_text(med: Medicine) -> str:
    if med.schedule_kind == "daily":
        return "daily"
    if med.schedule_kind == "alternate":
        return "alternate days"
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    return ",".join(names[d] for d in sorted(med.weekdays))


def render_text(plans: list[Plan], start: date, buffer_days: int,
                horizon_days: int, file_warnings: list[str]) -> str:
    lines = [
        f"Medicine refill plan from {start.isoformat()} "
        f"(reorder {buffer_days} day(s) before running out; "
        f"buying for {horizon_days} days)",
        "",
    ]
    for warning in file_warnings:
        lines.append(f"! {warning}")
    if file_warnings:
        lines.append("")
    total_cost = Decimal(0)
    any_cost = False
    for plan in sorted(plans, key=lambda p: (p.reorder_by, p.medicine.person)):
        med = plan.medicine
        lines.append(f"{med.person} - {med.name}  ({_pattern_text(med)}, {_schedule_text(med)})")
        lines.append(
            f"  In hand: {fmt_frac(med.tablets)} tablet(s) | "
            f"full days covered: {plan.full_days} | "
            f"last full dose: {plan.last_full_dose.isoformat() if plan.last_full_dose else 'none'}"
        )
        lines.append(
            f"  Runs out: {plan.run_out.isoformat()} | "
            f"reorder by: {plan.reorder_by.isoformat()}"
            + ("  <-- BUY NOW" if plan.order_now else "")
        )
        buy = f"  Buy for {horizon_days} days: {plan.strips_for_horizon} strip(s) of {med.strip_size}"
        if plan.cost_for_horizon is not None:
            buy += f" = Rs {plan.cost_for_horizon:.2f}"
            total_cost += plan.cost_for_horizon
            any_cost = True
        buy += f" (leftover after {horizon_days} days: {fmt_frac(plan.leftover_at_horizon)})"
        lines.append(buy)
        for warning in plan.warnings:
            lines.append(f"  ! {warning}")
        lines.append("")
    lines.append("One chemist trip - shopping list:")
    lines.extend("  " + line for line in chemist_lines(plans, horizon_days))
    if any_cost:
        lines.append(f"  Estimated total: Rs {total_cost:.2f}")
    lines += ["", DISCLAIMER]
    return "\n".join(lines) + "\n"


def chemist_lines(plans: list[Plan], horizon_days: int) -> list[str]:
    lines = []
    for plan in sorted(plans, key=lambda p: (p.medicine.person, p.medicine.name)):
        if plan.strips_for_horizon:
            med = plan.medicine
            lines.append(
                f"{med.name} - {plan.strips_for_horizon} strip(s) of {med.strip_size} "
                f"(for {med.person})"
            )
    return lines or [f"Nothing to buy for the next {horizon_days} days."]


def render_json(plans: list[Plan], start: date, buffer_days: int,
                horizon_days: int, file_warnings: list[str]) -> str:
    data = {
        "from": start.isoformat(),
        "buffer_days": buffer_days,
        "horizon_days": horizon_days,
        "file_warnings": file_warnings,
        "medicines": [
            {
                "person": p.medicine.person,
                "medicine": p.medicine.name,
                "pattern": _pattern_text(p.medicine),
                "schedule": _schedule_text(p.medicine),
                "tablets_in_hand": fmt_frac(p.medicine.tablets),
                "full_days_covered": p.full_days,
                "last_full_dose": p.last_full_dose.isoformat() if p.last_full_dose else None,
                "runs_out": p.run_out.isoformat(),
                "reorder_by": p.reorder_by.isoformat(),
                "buy_now": p.order_now,
                "strips_to_buy": p.strips_for_horizon,
                "strip_size": p.medicine.strip_size,
                "estimated_cost": str(p.cost_for_horizon) if p.cost_for_horizon is not None else None,
                "warnings": p.warnings,
            }
            for p in sorted(plans, key=lambda p: p.reorder_by)
        ],
        "chemist_list": chemist_lines(plans, horizon_days),
        "disclaimer": DISCLAIMER,
    }
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def render_ics(plans: list[Plan]) -> str:
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//dawai-khatm-kab//EN"]
    for i, plan in enumerate(sorted(plans, key=lambda p: p.reorder_by)):
        day = max(plan.reorder_by, plan.start)
        lines += [
            "BEGIN:VEVENT",
            f"UID:dawai-{i}-{day.isoformat()}@dawai-khatm-kab",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{day.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{(day + timedelta(days=1)).strftime('%Y%m%d')}",
            f"SUMMARY:Reorder {plan.medicine.name} for {plan.medicine.person} "
            f"(runs out {plan.run_out.isoformat()})",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="dawai",
        description="Count the tablets in hand and get the exact run-out "
                    "date, reorder date and one chemist shopping list.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan", help="plan refills from a medicines CSV")
    plan.add_argument("--file", required=True, help="CSV of medicines (see examples/medicines.csv)")
    plan.add_argument("--from", dest="start", default=None,
                      help="start date YYYY-MM-DD (default: today)")
    plan.add_argument("--buffer", type=int, default=7,
                      help="reorder this many days before running out (default 7)")
    plan.add_argument("--days", type=int, default=30,
                      help="buy enough strips for this many days (default 30)")
    plan.add_argument("--format", choices=("text", "json"), default="text")
    plan.add_argument("--ics", default=None, help="also write phone-calendar reminders to this .ics file")
    plan.add_argument("--chemist", default=None, help="also write the WhatsApp-ready chemist list to this file")
    args = parser.parse_args(argv)

    try:
        start = date.fromisoformat(args.start) if args.start else date.today()
        medicines, file_warnings = load_csv(args.file)
        plans = [plan_medicine(m, start, args.buffer, args.days) for m in medicines]
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.format == "json":
        sys.stdout.write(render_json(plans, start, args.buffer, args.days, file_warnings))
    else:
        sys.stdout.write(render_text(plans, start, args.buffer, args.days, file_warnings))
    try:
        if args.ics:
            with open(args.ics, "w", encoding="utf-8", newline="") as fh:
                fh.write(render_ics(plans))
        if args.chemist:
            with open(args.chemist, "w", encoding="utf-8") as fh:
                fh.write("Medicine order:\n" + "\n".join(chemist_lines(plans, args.days)) + "\n")
    except OSError as exc:
        print(f"error: could not write output file: {exc}", file=sys.stderr)
        return 2
    return 1 if any(p.order_now for p in plans) else 0


if __name__ == "__main__":
    raise SystemExit(main())
