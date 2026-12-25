import unittest
from datetime import date
from decimal import Decimal
from fractions import Fraction

from dawai.core import (Medicine, fmt_frac, parse_expiry, parse_money,
                        parse_pattern, parse_schedule, plan_medicine)

START = date(2026, 12, 25)  # a Friday


def med(**kw):
    base = dict(person="Papa", name="X", tablets=Fraction(20),
                pattern=(Fraction(1), Fraction(0), Fraction(1)))
    base.update(kw)
    return Medicine(**base)


class PatternTests(unittest.TestCase):
    def test_basic_and_half(self):
        self.assertEqual(parse_pattern("1-0-1"), (1, 0, 1))
        self.assertEqual(parse_pattern("1/2-0-1/2"),
                         (Fraction(1, 2), 0, Fraction(1, 2)))
        self.assertEqual(parse_pattern("0.5-0-0"), (Fraction(1, 2), 0, 0))

    def test_rejects_garbage(self):
        for bad in ("", "0-0-0", "1-0-1-0-1", "a-b-c", "1--1", "-1-0-1"):
            with self.assertRaises(ValueError, msg=bad):
                parse_pattern(bad)

    def test_schedule(self):
        self.assertEqual(parse_schedule("daily")[0], "daily")
        self.assertEqual(parse_schedule("alternate")[0], "alternate")
        kind, days = parse_schedule("Mon,Wed,Fri")
        self.assertEqual((kind, days), ("weekdays", frozenset({0, 2, 4})))
        with self.assertRaises(ValueError):
            parse_schedule("Funday")

    def test_expiry_month_end_and_leap(self):
        self.assertEqual(parse_expiry("02/2028"), date(2028, 2, 29))
        self.assertEqual(parse_expiry("2027-08"), date(2027, 8, 31))
        self.assertIsNone(parse_expiry(""))
        with self.assertRaises(ValueError):
            parse_expiry("13/2027")

    def test_money_indian_formats(self):
        self.assertEqual(parse_money("₹1,250/-"), Decimal("1250"))
        self.assertIsNone(parse_money(""))
        with self.assertRaises(ValueError):
            parse_money("-5")


class PlanTests(unittest.TestCase):
    def test_twice_daily_exact(self):
        # 20 tablets at 2/day from 25 Dec: last full dose 3 Jan, out 4 Jan.
        p = plan_medicine(med(), START, buffer_days=7, horizon_days=30)
        self.assertEqual(p.last_full_dose, date(2027, 1, 3))
        self.assertEqual(p.run_out, date(2027, 1, 4))
        self.assertEqual(p.full_days, 10)
        self.assertEqual(p.reorder_by, date(2026, 12, 28))
        self.assertFalse(p.order_now)
        # 30 days need 60, have 20, strips of 10 -> 4, leftover 0.
        self.assertEqual((p.strips_for_horizon, p.leftover_at_horizon), (4, 0))

    def test_odd_tablet_partial_day(self):
        # 21 tablets: 10 full days, morning of day 11 taken, night missing.
        p = plan_medicine(med(tablets=Fraction(21)), START)
        self.assertEqual(p.last_full_dose, date(2027, 1, 4))
        self.assertEqual(p.run_out, date(2027, 1, 4))
        self.assertEqual(p.full_days, 10)

    def test_taken_today_shifts(self):
        # Morning already taken (stock counted after it): 23 left covers
        # tonight + 11 full days.
        p = plan_medicine(med(tablets=Fraction(23), taken_today=1), START)
        self.assertEqual(p.last_full_dose, date(2027, 1, 5))
        self.assertEqual(p.run_out, date(2027, 1, 6))

    def test_half_tablets_exact_fractions(self):
        p = plan_medicine(med(tablets=Fraction(9),
                              pattern=(Fraction(1, 2), 0, Fraction(1, 2))), START)
        self.assertEqual(p.full_days, 9)
        self.assertEqual(p.run_out, date(2027, 1, 3))

    def test_alternate_days(self):
        p = plan_medicine(med(tablets=Fraction(3), pattern=(Fraction(1), 0, 0),
                              schedule_kind="alternate", weekdays=frozenset()), START)
        # Doses 25, 27, 29 Dec; next due 31 Dec is missing.
        self.assertEqual(p.last_full_dose, date(2026, 12, 29))
        self.assertEqual(p.run_out, date(2026, 12, 31))

    def test_weekly_weekday(self):
        # START is Friday; Monday-only, 2 tablets: 28 Dec, 4 Jan, out 11 Jan.
        p = plan_medicine(med(tablets=Fraction(2), pattern=(Fraction(1), 0, 0),
                              schedule_kind="weekdays", weekdays=frozenset({0})), START)
        self.assertEqual(p.last_full_dose, date(2027, 1, 4))
        self.assertEqual(p.run_out, date(2027, 1, 11))

    def test_zero_stock_buy_now(self):
        p = plan_medicine(med(tablets=Fraction(0)), START)
        self.assertEqual(p.run_out, START)
        self.assertIsNone(p.last_full_dose)
        self.assertTrue(p.order_now)
        self.assertTrue(any("already out" in w for w in p.warnings))

    def test_reorder_buffer_past_means_buy_now(self):
        p = plan_medicine(med(tablets=Fraction(10)), START, buffer_days=7)
        self.assertTrue(p.order_now)  # out 30 Dec, reorder was 23 Dec

    def test_strip_rounding_and_cost(self):
        p = plan_medicine(med(tablets=Fraction(40), strip_size=15,
                              price=Decimal("62")), START, horizon_days=30)
        # Need 60, short 20 -> 2 strips of 15, leftover 10, cost 124.
        self.assertEqual(p.strips_for_horizon, 2)
        self.assertEqual(p.leftover_at_horizon, 10)
        self.assertEqual(p.cost_for_horizon, Decimal("124"))

    def test_enough_stock_buys_nothing(self):
        p = plan_medicine(med(tablets=Fraction(90)), START, horizon_days=30)
        self.assertEqual(p.strips_for_horizon, 0)
        self.assertEqual(p.leftover_at_horizon, 30)

    def test_expiry_waste_warning(self):
        p = plan_medicine(med(tablets=Fraction(200), expiry=date(2027, 1, 31)), START)
        self.assertTrue(any("may go to waste" in w for w in p.warnings))

    def test_expired_stock_warning(self):
        p = plan_medicine(med(expiry=date(2026, 11, 30)), START)
        self.assertTrue(any("has passed" in w for w in p.warnings))

    def test_no_expiry_warning_when_finishes_first(self):
        p = plan_medicine(med(expiry=date(2027, 8, 31)), START)
        self.assertFalse(any("expir" in w.lower() for w in p.warnings))

    def test_absurd_stock_rejected(self):
        with self.assertRaises(ValueError):
            plan_medicine(med(tablets=Fraction(100000)), START)

    def test_fmt_frac(self):
        self.assertEqual(fmt_frac(Fraction(3, 2)), "1 1/2")
        self.assertEqual(fmt_frac(Fraction(1, 2)), "1/2")
        self.assertEqual(fmt_frac(Fraction(4)), "4")


if __name__ == "__main__":
    unittest.main()
