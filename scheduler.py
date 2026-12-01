"""Calendar, coverage-first generation, validation and targeted repairs."""
from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from data import POLICIES, assignments, rows, save_assignments


def month_days(month):
    year, number = map(int, month.split("-"))
    return [date(year, number, day) for day in range(1, monthrange(year, number)[1] + 1)]


@dataclass(frozen=True)
class Coverage:
    day: str
    rule: int
    required: int
    assigned: tuple
    valid: tuple
    eligible: tuple
    calendar: str

    @property
    def gap(self):
        return max(0, self.required - len(self.valid))


@dataclass(frozen=True)
class Issue:
    severity: str
    day: str
    rule: int
    reason: str


@dataclass
class Report:
    coverage: dict
    issues: list

    @property
    def blockers(self):
        return [issue for issue in self.issues if issue.severity == "Blocking"]


class Model:
    """A read-only scheduling snapshot. SQLite owns the configuration."""
    def __init__(self, db):
        self.rules = {row["id"]: row for row in rows(db, "rules")}
        self.employees = {row["id"]: row for row in rows(db, "employees")}
        self.brands = {row["id"]: row for row in rows(db, "brands")}
        self.processes = {row["id"]: row for row in rows(db, "processes")}
        self.pods = {row["id"]: row for row in rows(db, "pods")}
        self.holidays = {row["day"]: row["name"] for row in rows(db, "holidays")}
        self.absences = {(row["day"], row["employee"]): row["kind"]
                         for row in rows(db, "absences")}
        self.offs = {(row["weekday"], row["employee"]): row["kind"]
                     for row in rows(db, "weekly_offs")}
        self.overrides = {(row["day"], row["rule"]): row["minimum"]
                          for row in rows(db, "overrides")}
        self.allocations = defaultdict(dict)
        for row in rows(db, "allocations"):
            self.allocations[row["rule"]][row["employee"]] = row["role"]

    def rule_name(self, rule_id):
        rule = self.rules[rule_id]
        return f"{self.brands[rule['brand']]['name']} / {self.processes[rule['process']]['name']}"

    def duty(self, day, rule_id):
        rule = self.rules[rule_id]
        holiday = self.holidays.get(day.isoformat())
        if holiday and rule["policy"] != POLICIES[0]:
            return 0, f"Closed for {holiday}"
        if day.weekday() == 6 and rule["policy"] == POLICIES[2]:
            return 0, "Closed on Sunday"
        key = (day.isoformat(), rule_id)
        if key in self.overrides:
            minimum = self.overrides[key]
            return minimum, "Date-specific minimum" if minimum else "Closed by date override"
        return rule["minimum"], "Open"

    def hard_reasons(self, day, employee):
        reasons = []
        absence = self.absences.get((day.isoformat(), employee))
        if absence:
            reasons.append(absence)
        if self.offs.get((day.weekday(), employee)) == "Fixed":
            reasons.append("Fixed weekly off")
        return reasons

    def preferred_off(self, day, employee):
        return self.offs.get((day.weekday(), employee)) == "Preferred"

    def eligible(self, day, rule):
        return tuple(sorted(employee for employee in self.allocations[rule]
                            if not self.hard_reasons(day, employee)))

    def compatible(self, first, second):
        a, b = self.rules[first], self.rules[second]
        if a["block"] != b["block"]:
            return True
        return a["brand"] == b["brand"] and bool(a["queue"]) and a["queue"] == b["queue"]


def validate(model, days, roster):
    """Count only distinct, eligible, available and compatible assignments."""
    roster = set(roster)
    slots = defaultdict(set)
    for day, rule, employee in roster:
        slots[day, rule].add(employee)
    coverage, issues = {}, []
    for day in days:
        stamp = day.isoformat()
        valid_by_rule = defaultdict(set)
        duties_by_employee = defaultdict(list)

        def issue(rule, reason, severity="Blocking"):
            issues.append(Issue(severity, stamp, rule, reason))

        for rule in model.rules:
            required, _ = model.duty(day, rule)
            for employee in sorted(slots[stamp, rule]):
                name = model.employees[employee]["name"]
                reasons = model.hard_reasons(day, employee)
                if not required:
                    reasons.append("Process is closed")
                if employee not in model.allocations[rule]:
                    reasons.append("No authorized allocation")
                if reasons:
                    issue(rule, f"{name}: {', '.join(reasons)}")
                    continue
                duties_by_employee[employee].append(rule)

        for employee, rules in duties_by_employee.items():
            name = model.employees[employee]["name"]
            for rule in rules:
                overlaps = [other for other in rules
                            if other != rule and not model.compatible(rule, other)]
                if overlaps:
                    others = ", ".join(model.rule_name(other) for other in overlaps)
                    issue(rule, f"{name}: incompatible overlapping work with {others}")
                    continue
                valid_by_rule[rule].add(employee)
                if model.preferred_off(day, employee):
                    issue(rule, f"{name}: preferred weekly off was missed", "Warning")

        for rule in model.rules:
            required, calendar = model.duty(day, rule)
            eligible = model.eligible(day, rule) if required else ()
            slot = Coverage(stamp, rule, required, tuple(sorted(slots[stamp, rule])),
                            tuple(sorted(valid_by_rule[rule])), eligible, calendar)
            coverage[stamp, rule] = slot
            if slot.gap:
                absent = []
                for employee in model.allocations[rule]:
                    reasons = model.hard_reasons(day, employee)
                    if reasons:
                        absent.append(f"{model.employees[employee]['name']} ({', '.join(reasons)})")
                reason = "No authorized, available employees" if not eligible else "Insufficient valid coverage"
                if absent:
                    reason += ". Unavailable allocations: " + ", ".join(absent)
                issue(rule, reason)
    return Report(coverage, issues)


def ranked_candidates(model, day, rule):
    return sorted(model.eligible(day, rule), key=lambda employee: (
        model.preferred_off(day, employee),
        model.allocations[rule][employee] != "Core",
        employee,
    ))


def generate(model, days):
    """Cover the least flexible duties first, letting valid options drive preferences."""
    roster = set()
    for day in days:
        stamp = day.isoformat()
        duties = defaultdict(list)
        for rule in sorted(model.rules, key=lambda rule: (len(model.eligible(day, rule)), rule)):
            required, _ = model.duty(day, rule)
            filled = 0
            for employee in ranked_candidates(model, day, rule):
                if filled == required:
                    break
                if all(model.compatible(rule, other) for other in duties[employee]):
                    roster.add((stamp, rule, employee))
                    duties[employee].append(rule)
                    filled += 1
    return roster, validate(model, days, roster)


def review_edit(model, day, before, after):
    """Return the shared validation result and slots whose valid coverage changed."""
    dates = [date.fromisoformat(day)]
    old = validate(model, dates, before)
    new = validate(model, dates, after)
    return new, coverage_changes(old, new)


def coverage_changes(before, after):
    return [(after.coverage[key], len(old.valid))
            for key, old in before.coverage.items()
            if key in after.coverage
            and (old.valid, old.required) != (after.coverage[key].valid, after.coverage[key].required)]


def repair_day(model, day, roster):
    """Propose safe additions. Leave existing assignments and other dates in place."""
    stamp = day.isoformat()
    original = {row for row in roster if row[0] == stamp}
    proposed = original.copy()
    report = validate(model, [day], proposed)
    ordered_slots = sorted(report.coverage.values(), key=lambda slot: (len(slot.eligible), slot.rule))
    for slot in ordered_slots:
        key = (stamp, slot.rule)
        for employee in ranked_candidates(model, day, slot.rule):
            if not report.coverage[key].gap:
                break
            addition = (*key, employee)
            if addition in proposed:
                continue
            trial = proposed | {addition}
            checked = validate(model, [day], trial)
            improved = checked.coverage[key].gap < report.coverage[key].gap
            preserved = all(
                set(old.valid) <= set(checked.coverage[other_key].valid)
                for other_key, old in report.coverage.items()
            )
            if improved and preserved:
                proposed, report = trial, checked
    return proposed - original


def finalize(db, month):
    with db:
        roster = db.execute("SELECT month FROM rosters WHERE month = ?", (month,)).fetchone()
        if not roster or validate(Model(db), month_days(month), assignments(db, month)).blockers:
            return False
        db.execute("UPDATE rosters SET finalized = 1 WHERE month = ?", (month,))
        return True


def edit_slot(db, month, day, rule, employees):
    before = assignments(db, month)
    after = {row for row in before if row[:2] != (day, rule)}
    after.update((day, rule, employee) for employee in employees)
    report, changes = review_edit(Model(db), day, before, after)
    save_assignments(db, month, before, after)
    return report, changes
