from datetime import date
import sqlite3
import unittest

from data import POLICIES, assignments, save_assignments, save_config
from scheduler import (
    Model, coverage_changes, edit_slot, finalize, generate, month_days, repair_day,
    review_edit, validate,
)
from seed import DEMO_MONTH, MULTI_DAY, MULTI_EMPLOYEE, SINGLE_DAY, SINGLE_EMPLOYEE, demo_database


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.db = demo_database()
        self.addCleanup(self.db.close)
        self.model = Model(self.db)
        self.days = month_days(DEMO_MONTH)

    def report(self, stamp, roster):
        return validate(Model(self.db), [date.fromisoformat(stamp)], roster)

    def absence(self, employee, stamp, kind="Unavailable"):
        save_config(self.db, "absences", None, {"employee": employee, "day": stamp, "kind": kind})

    def test_calendar_policies_and_distinct_employee_offs(self):
        sunday, holiday = map(date.fromisoformat, ("2026-12-06", "2026-12-25"))
        self.assertEqual(self.model.duty(sunday, 1)[0], 1)
        self.assertEqual(self.model.duty(holiday, 1)[0], 1)
        self.assertEqual(self.model.duty(sunday, 3)[0], 1)
        self.assertEqual(self.model.duty(holiday, 3)[0], 0)
        self.assertEqual(self.model.duty(sunday, 2)[0], 0)
        self.assertEqual(self.model.duty(holiday, 2)[0], 0)
        self.assertEqual(self.model.offs[(3, 11)], "Fixed")
        self.assertEqual(self.model.offs[(4, 12)], "Fixed")
        self.assertIn(11, self.model.eligible(holiday, 21))
        self.assertNotIn(12, self.model.eligible(holiday, 21))

    def test_fixed_preferred_and_generator_order(self):
        stamp = "2026-12-10"  # Thursday
        day = date.fromisoformat(stamp)
        self.assertTrue(self.model.preferred_off(day, 6))
        self.assertIn(6, self.model.eligible(day, 11))
        self.assertNotIn(11, self.model.eligible(day, 21))
        roster, _ = generate(self.model, [day])
        self.assertIn((stamp, 11, 21), roster)
        self.assertNotIn((stamp, 11, 6), roster)
        self.db.execute("DELETE FROM allocations WHERE employee=21 AND rule=11")
        replacement, report = generate(Model(self.db), [day])
        self.assertIn((stamp, 11, 6), replacement)
        self.assertTrue(any("preferred weekly off" in issue.reason for issue in report.issues))
        self.assertFalse(report.blockers)
        invalid = self.report(stamp, {(stamp, 21, 11)})
        self.assertEqual(invalid.coverage[stamp, 21].valid, ())
        self.assertTrue(any("Fixed weekly off" in issue.reason for issue in invalid.blockers))

    def test_planned_leave_and_comp_off(self):
        for stamp, employee, rule, reason in [
            ("2026-12-09", 13, 22, "Planned leave"),
            ("2026-12-08", 3, 5, "Approved comp-off"),
        ]:
            with self.subTest(reason=reason):
                report = self.report(stamp, [(stamp, rule, employee)])
                self.assertEqual(report.coverage[stamp, rule].valid, ())
                self.assertTrue(any(reason in issue.reason for issue in report.blockers))
                roster, report = generate(self.model, [date.fromisoformat(stamp)])
                self.assertNotIn((stamp, rule, employee), roster)
                self.assertFalse(report.blockers)

    def test_date_minimum_and_closed_calendar_precedence(self):
        self.assertEqual(self.model.duty(date.fromisoformat(MULTI_DAY), 21)[0], 2)
        self.assertEqual(self.model.duty(date(2026, 12, 12), 21)[0], 1)
        self.db.execute("INSERT INTO overrides(rule, day, minimum) VALUES (2,'2026-12-06',3)")
        self.db.execute("INSERT INTO overrides(rule, day, minimum) VALUES (1,'2026-12-12',0)")
        model = Model(self.db)
        self.assertEqual(model.duty(date(2026, 12, 6), 2)[0], 0)
        self.assertEqual(model.duty(date(2026, 12, 12), 1)[0], 0)

    def test_compatible_shared_queue_and_separate_blocks(self):
        report = self.report(SINGLE_DAY, [(SINGLE_DAY, 1, 1), (SINGLE_DAY, 2, 1)])
        self.assertEqual(report.coverage[SINGLE_DAY, 1].valid, (1,))
        self.assertEqual(report.coverage[SINGLE_DAY, 2].valid, (1,))
        stamp = "2026-12-09"
        report = self.report(stamp, [(stamp, 3, 2), (stamp, 4, 2)])
        self.assertEqual(report.coverage[stamp, 3].valid, (2,))
        self.assertEqual(report.coverage[stamp, 4].valid, (2,))

    def test_invalid_assignments_never_hide_coverage_gaps(self):
        stamp = SINGLE_DAY
        self.db.execute("INSERT INTO allocations(employee, rule, role) VALUES (1,3,'Backup')")
        report = self.report(stamp, [(stamp, 1, 1), (stamp, 3, 1), (stamp, 1, 2)])
        for rule in (1, 3):
            self.assertEqual(report.coverage[stamp, rule].valid, ())
            self.assertEqual(report.coverage[stamp, rule].gap, 1)
        self.assertTrue(any("No authorized allocation" in issue.reason for issue in report.blockers))
        self.assertTrue(any("incompatible overlapping work" in issue.reason for issue in report.blockers))

    def test_distinct_people_count_once(self):
        item = ("2026-12-18", 21, 11)
        report = self.report(item[0], [item, item])
        self.assertEqual(report.coverage[item[:2]].valid, (11,))
        self.assertEqual(report.coverage[item[:2]].gap, 1)

    def test_baseline_staffing_mix_and_determinism(self):
        roster, report = generate(self.model, self.days)
        staffing = {brand: set() for brand in self.model.brands}
        for rule, people in self.model.allocations.items():
            staffing[self.model.rules[rule]["brand"]].update(
                employee for employee, role in people.items() if role == "Core"
            )
        self.assertEqual(len(self.model.employees), 32)
        self.assertEqual(len(self.model.pods), 4)
        self.assertEqual(len(self.model.brands), 12)
        self.assertEqual(len(self.model.processes), 4)
        self.assertEqual(sorted(map(len, staffing.values())), [1] * 10 + [2, 3])
        self.assertEqual(len({employee for _, _, employee in roster}), 27)
        self.assertEqual(len(roster), 671)
        self.assertEqual(len(report.coverage), 744)
        self.assertEqual(report.issues, [])
        self.assertEqual(generate(self.model, self.days)[0], roster)

    def test_single_resource_demo_and_safe_replacement(self):
        roster, baseline = generate(self.model, self.days)
        invalid = {(SINGLE_DAY, rule, SINGLE_EMPLOYEE) for rule in (1, 2)}
        self.assertLessEqual(invalid, roster)
        self.absence(SINGLE_EMPLOYEE, SINGLE_DAY)
        day = date.fromisoformat(SINGLE_DAY)
        model = Model(self.db)
        report = validate(model, self.days, roster)
        self.assertEqual({slot.rule for slot, _ in coverage_changes(baseline, report)}, {1, 2})
        self.assertEqual({slot.rule for slot in report.coverage.values() if slot.gap}, {1, 2})
        additions = repair_day(model, day, roster - invalid)
        self.assertEqual(additions, {(SINGLE_DAY, 1, 16), (SINGLE_DAY, 2, 16)})
        fixed = validate(model, self.days, (roster - invalid) | additions)
        self.assertFalse(fixed.blockers)
        self.absence(16, SINGLE_DAY)
        self.assertNotIn((SINGLE_DAY, 1, 16), repair_day(Model(self.db), day, roster - invalid))
        self.assertEqual(self.report(SINGLE_DAY, roster - invalid).coverage[SINGLE_DAY, 1].gap, 1)

    def test_multi_resource_demo_threshold(self):
        roster, baseline = generate(self.model, self.days)
        self.assertEqual(baseline.coverage[MULTI_DAY, 21].valid, (11, 26))
        self.absence(MULTI_EMPLOYEE, MULTI_DAY)
        self.assertEqual(self.report(MULTI_DAY, roster).coverage[MULTI_DAY, 21].valid, (26,))
        self.assertEqual(self.report(MULTI_DAY, roster).coverage[MULTI_DAY, 21].gap, 1)
        new, = repair_day(Model(self.db), date.fromisoformat(MULTI_DAY), roster)
        self.assertEqual(new, (MULTI_DAY, 21, 32))
        self.assertFalse(self.report(MULTI_DAY, roster - {(MULTI_DAY, 21, 11)} | {new}).blockers)

    def test_cross_brand_move_opens_gap_and_repair_preserves_existing_coverage(self):
        stamp = SINGLE_DAY
        day = date.fromisoformat(stamp)
        self.db.execute("INSERT INTO allocations(employee, rule, role) VALUES (1,3,'Backup')")
        model = Model(self.db)
        roster, _ = generate(model, [day])
        no_clay_support = roster - {(stamp, 3, 2)}
        # Asha could be moved to Clay Harbor, but this would uncover Fern & Finch Support.
        moved = no_clay_support - {(stamp, 1, 1), (stamp, 2, 1)} | {(stamp, 3, 1)}
        report, changes = review_edit(model, stamp, no_clay_support, moved)
        self.assertTrue(report.coverage[stamp, 1].gap)
        self.assertEqual(report.coverage[stamp, 3].gap, 0)
        self.assertEqual({slot.rule for slot, _ in changes}, {1, 2, 3})
        self.assertNotIn((stamp, 3, 1), repair_day(model, day, no_clay_support))

    def test_manual_edit_finalization_and_unrelated_edit_preservation(self):
        roster, _ = generate(self.model, self.days)
        save_assignments(self.db, DEMO_MONTH, set(), roster)
        self.assertTrue(finalize(self.db, DEMO_MONTH))
        edit_slot(self.db, DEMO_MONTH, SINGLE_DAY, 1, [])
        self.assertFalse(finalize(self.db, DEMO_MONTH))
        # Change another roster row and the configuration without restoring the missing slot.
        edit_slot(self.db, DEMO_MONTH, SINGLE_DAY, 2, [16])
        save_config(self.db, "processes", 4, {"name": "NDR management"})
        edited = assignments(self.db, DEMO_MONTH)
        self.assertNotIn((SINGLE_DAY, 1, 1), edited)
        self.assertIn((SINGLE_DAY, 2, 16), edited)
        self.assertEqual({row for row in roster if row[0] != SINGLE_DAY},
                         {row for row in edited if row[0] != SINGLE_DAY})
        edit_slot(self.db, DEMO_MONTH, SINGLE_DAY, 1, [1])
        self.assertTrue(finalize(self.db, DEMO_MONTH))
        save_config(self.db, "rules", 1, {
            "brand": 1, "process": 1, "policy": POLICIES[0], "minimum": 2, "block": 1, "queue": "Inbox",
        })
        self.assertFalse(finalize(self.db, DEMO_MONTH))

    def test_allocation_crud_and_reference_validation(self):
        with self.assertRaises(sqlite3.IntegrityError):
            save_config(self.db, "allocations", None, {"employee": 999, "rule": 1, "role": "Core"})
        save_config(self.db, "allocations", None, {"employee": 28, "rule": 1, "role": "Backup"})
        key = self.db.execute("SELECT id FROM allocations WHERE employee=28 AND rule=1").fetchone()[0]
        self.assertEqual(Model(self.db).allocations[1][28], "Backup")
        save_config(self.db, "allocations", key, {"employee": 28, "rule": 1, "role": "Core"})
        self.assertEqual(Model(self.db).allocations[1][28], "Core")
        save_config(self.db, "allocations", key)
        self.assertNotIn(28, Model(self.db).allocations[1])
        with self.assertRaises(ValueError):
            save_config(self.db, "pods", 1, {"name": "Harbor", "lead": 29})

    def test_seed_sessions_do_not_share_edits(self):
        another = demo_database()
        self.addCleanup(another.close)
        self.absence(SINGLE_EMPLOYEE, SINGLE_DAY)
        self.assertNotIn((SINGLE_DAY, SINGLE_EMPLOYEE), Model(another).absences)


if __name__ == "__main__":
    unittest.main()
