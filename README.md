# dawai-khatm-kab — when do the tablets run out?

Count the tablets left in each strip at home, and this tells you the exact
date each medicine runs out, the date to reorder by, and how many strips to
buy so the whole family's medicines come home in **one chemist trip**.

Made for the common Indian household scene: Papa's BP tablet is `1-0-1`,
Mummy's sugar tablet comes in strips of 15, Dadi takes half a tablet, and
nobody notices a strip is finishing until the dose is missed. As one guide
for families managing parents' medicines puts it: "Running out is one of
the most common reasons doses get skipped." (Tendlo, Dec 2026 —
https://www.tendlo.in/articles/manage-parents-medicines-from-abroad)
The same guide's advice — reorder when about a week of stock is left — is
this tool's default.

**Counting only.** This tool never decides or changes a dose. It takes the
pattern your doctor already prescribed and counts tablets. It does not
check interactions, suggest substitutes, or advise on missed doses. If a
strip looks expired or a dose was missed, ask the doctor/chemist.

## Use it

You need Python 3.10+ and nothing else — no account, no internet, no
install:

```bash
git clone https://github.com/shouvikkkk/dawai-khatm-kab
cd dawai-khatm-kab
python3 -m dawai plan --file examples/medicines.csv --from 2026-12-25
```

Then make your own list. Copy `examples/medicines.csv`, count the tablets
in hand for each medicine, and fill one row each:

```csv
person,medicine,tablets_in_hand,pattern,strip_size,price_per_strip,expiry,schedule,taken_today
Papa,BP tablet 5mg,23,1-0-1,10,85,08/2027,daily,1
Mummy,Sugar tablet 500mg,40,1-0-1,15,62,03/2027,daily,0
Papa,Weekly tablet,6,1-0-0,4,120,11/2027,Mon,0
Dadi,Half tablet,9,1/2-0-1/2,10,45,06/2027,daily,0
```

What each column means, in plain words:

| Column | Meaning |
|---|---|
| `person` | Whose medicine it is (Papa, Mummy, Dadi…) |
| `medicine` | Name exactly as written on the strip, with strength |
| `tablets_in_hand` | Count them: loose tablets + full strips. Halves count too (`9.5`) |
| `pattern` | Doctor's pattern: morning-afternoon-night, e.g. `1-0-1`, `1-1-1`, `1/2-0-1/2` |
| `strip_size` | Tablets in one strip at the chemist (10, 15, 30…) |
| `price_per_strip` | Optional, for the estimated bill |
| `expiry` | Optional, as printed on the strip (`08/2027`) |
| `schedule` | `daily` (default), `alternate`, or days like `Mon` / `Mon,Wed,Fri` |
| `taken_today` | How many of today's doses are already taken (stock counted after them) |

## What you get

```text
Papa - Example BP tablet 5mg  (1-0-1, daily)
  In hand: 23 tablet(s) | full days covered: 12 | last full dose: 2027-01-05
  Runs out: 2027-01-06 | reorder by: 2026-12-30
  Buy for 30 days: 4 strip(s) of 10 = Rs 340.00 (leftover after 30 days: 4)
```

Plus one combined chemist shopping list for everybody, an estimated total,
and warnings when a strip expires before it finishes or the reorder date
has already arrived.

Useful options:

```bash
# Buy for 90 days instead of 30, reorder 10 days early
python3 -m dawai plan --file medicines.csv --days 90 --buffer 10

# Phone-calendar reminders + a WhatsApp-ready list for the chemist
python3 -m dawai plan --file medicines.csv --ics reminders.ics --chemist list.txt

# Machine-readable output
python3 -m dawai plan --file medicines.csv --format json
```

Exit code is `1` when something must be bought now, `0` when all is well,
`2` when the file has a mistake (the message names the line).

## Why not just divide tablets by doses per day?

Because real strips break that maths: half-tablets, alternate-day and
weekly doses, a morning dose already taken today, strips of 15 instead of
10, a strip expiring before it finishes, and four family members running
out on four different dates. This tool simulates every dose day by day
with exact fractions (no float drift), so the run-out date is the actual
first missed dose — including the awkward case where the morning tablet
exists but the night one does not.

Reminder apps alarm at dose time and pharmacy apps reorder inside their
own store; neither counts the strips already in your drawer for the whole
family, offline, with no account.

## Honest limitations

- It counts what you typed. A wrong count or an old prescription pattern
  gives a confidently wrong date — recount after every doctor visit.
- Alternate-day counting assumes today (or `--from`) is a dose day.
- Expiry is month-level, as printed on strips; "may go to waste" is an
  estimate, and expired stock is flagged, never silently trusted.
- Prices are whatever you entered; the total is an estimate, not a bill.
- No dose, substitute, interaction, or missed-dose advice — by design.

## Tests

```bash
python3 -m unittest discover -s tests
```

27 tests: patterns and half-tablets, taken-today, alternate/weekly
schedules, strip rounding and cost, expiry warnings, CSV mistakes with
line numbers, JSON/ICS/chemist-list output, exit codes.

## Licence

MIT — see [LICENSE](LICENSE).
