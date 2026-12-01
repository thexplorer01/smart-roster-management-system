"""Streamlit entry point for the fictional Datastraw roster demo."""
from datetime import date

import pandas as pd
import streamlit as st

from data import assignments, save_assignments, save_config
from scheduler import (
    Model, coverage_changes, edit_slot, finalize, generate, month_days, repair_day, validate,
)
from seed import (
    DEMO_MONTH, MULTI_DAY, MULTI_EMPLOYEE, SINGLE_DAY, SINGLE_EMPLOYEE, demo_database,
)
from settings import configuration

st.set_page_config(page_title="Smart Roster Management System", layout="wide")


def names(model, keys):
    return ", ".join(model.employees[key]["name"] for key in keys)


def coverage_row(model, slot):
    rule = model.rules[slot.rule]
    return {
        "Date": slot.day, "Brand": model.brands[rule["brand"]]["name"],
        "Process": model.processes[rule["process"]]["name"], "Calendar": slot.calendar,
        "Required": slot.required, "Valid": len(slot.valid), "Gap": slot.gap,
        "Valid employees": names(model, slot.valid), "All assigned": names(model, slot.assigned),
        "Available allocations": names(model, slot.eligible),
    }


def issue_rows(model, report):
    return [
        {"Severity": issue.severity, "Reason": issue.reason,
         **coverage_row(model, report.coverage[issue.day, issue.rule])}
        for issue in report.issues
    ]


def show_table(records):
    st.dataframe(pd.DataFrame(records), hide_index=True, width="stretch")


def employee_rows(model, days, report, employees):
    working = {}
    for slot in report.coverage.values():
        for employee in slot.valid:
            working.setdefault((slot.day, employee), []).append(model.rule_name(slot.rule))
    records = []
    for day in days:
        stamp = day.isoformat()
        for employee in employees:
            person = model.employees[employee]
            duties = working.get((stamp, employee), [])
            reasons = model.hard_reasons(day, employee)
            if duties:
                status = "Client work"
            elif reasons:
                status = " + ".join(reasons)
            elif model.preferred_off(day, employee):
                status = "Preferred weekly off"
            else:
                status = "Pod duty / relief reserve"
            records.append({
                "Date": stamp, "Employee": person["name"],
                "Pod": model.pods[person["pod"]]["name"], "Status": status,
                "Client duties": " · ".join(duties), "Public holiday": model.holidays.get(stamp, ""),
                "Preferred off": (
                    ("Missed" if duties else "No client work")
                    if model.preferred_off(day, employee) else ""
                ),
            })
    return records


def coverage_view(model, days, report):
    st.header("Roster views")
    view = st.radio("View", ["Company-wide", "Pod", "Brand", "Process", "Employee"],
                    horizontal=True)
    employees = list(model.employees)
    rules = set(model.rules)
    if view == "Pod":
        pod = st.selectbox("Pod", list(model.pods), format_func=lambda key: model.pods[key]["name"])
        if pod is None:
            return
        lead = model.pods[pod]["lead"]
        st.caption("Pod lead · " + (names(model, [lead]) if lead else "Unassigned"))
        employees = [key for key, person in model.employees.items() if person["pod"] == pod]
        rules = {key for key in rules if model.brands[model.rules[key]["brand"]]["pod"] == pod}
        st.caption("Coverage follows the brand’s pod. Employee rows include cross-pod work.")
    elif view == "Brand":
        brand = st.selectbox("Brand", list(model.brands),
                             format_func=lambda key: model.brands[key]["name"])
        rules = {key for key in rules if model.rules[key]["brand"] == brand}
        with st.expander("Core staffing and authorized backups"):
            show_table([
                {"Process": model.processes[model.rules[rule]["process"]]["name"],
                 "Core": names(model, [key for key, role in model.allocations[rule].items()
                                       if role == "Core"]),
                 "Authorized backups": names(model, [key for key, role in model.allocations[rule].items()
                                                      if role == "Backup"])}
                for rule in sorted(rules)
            ])
    elif view == "Process":
        process = st.selectbox("Process", list(model.processes),
                               format_func=lambda key: model.processes[key]["name"])
        rules = {key for key in rules if model.rules[key]["process"] == process}
    elif view == "Employee":
        employee = st.selectbox("Employee", list(model.employees),
                                format_func=lambda key: model.employees[key]["name"])
        employees = [employee] if employee else []

    day_filter = st.selectbox("Day filter", [None, *days],
                              format_func=lambda day: day.isoformat() if day else "Whole month")
    visible_days = [day_filter] if day_filter else days
    stamps = {day.isoformat() for day in visible_days}
    if view != "Employee":
        st.subheader("Daily client coverage")
        show_table([coverage_row(model, slot) for slot in report.coverage.values()
                    if slot.rule in rules and slot.day in stamps])
    if view in {"Company-wide", "Pod", "Employee"}:
        st.subheader("Employee calendar")
        st.caption("Pod duty / relief reserve means available without valid client work. It is not a client assignment.")
        show_table(employee_rows(model, visible_days, report, employees))


def export_button(label, records, filename, columns=None):
    data = pd.DataFrame(records, columns=columns).to_csv(index=False).encode("utf-8-sig")
    st.download_button(label, data, filename, "text/csv", on_click="ignore")


def exports(model, days, report, status, month):
    st.header("Downloads")
    st.caption(f"Roster status at export · {status}")
    suffix = status.lower().replace(" ", "-")
    coverage = [{"Roster status": status, **coverage_row(model, slot)}
                for slot in report.coverage.values()]
    employee_calendar = [{"Roster status": status, **row}
                         for row in employee_rows(model, days, report, model.employees)]
    export_button("Download roster coverage CSV", coverage, f"roster-{month}-{suffix}.csv")
    export_button("Download employee calendar CSV", employee_calendar,
                  f"employees-{month}-{suffix}.csv")
    conflicts = issue_rows(model, report)
    if conflicts:
        export_button("Download conflicts CSV", conflicts, f"conflicts-{month}-{suffix}.csv")
    export_button("Download allocations CSV", [
        {"Brand / process": model.rule_name(rule), "Employee": names(model, [employee]),
         "Role": role} for rule, employees in model.allocations.items()
        for employee, role in employees.items()
    ], "allocations.csv", ["Brand / process", "Employee", "Role"])
    export_button("Download operating rules CSV", [
        {"Brand / process": model.rule_name(rule), "Policy": row["policy"],
         "Minimum": row["minimum"], "Work block": row["block"], "Shared queue": row["queue"]}
        for rule, row in model.rules.items()
    ], "operating-rules.csv", ["Brand / process", "Policy", "Minimum", "Work block", "Shared queue"])


def show_impact(model, month):
    impact = st.session_state.get("impact")
    if impact and impact[0] == month:
        changes = impact[1]
        if changes:
            st.subheader("Coverage impact of last change")
            brands = {model.rules[slot.rule]["brand"] for slot, _ in changes if slot.rule in model.rules}
            if len(brands) > 1:
                st.warning(f"Valid coverage changed across {len(brands)} brands.")
            show_table([{"Before valid": previous, **coverage_row(model, slot)}
                        for slot, previous in changes if slot.rule in model.rules])
        else:
            st.caption("The last change did not change valid coverage in this month.")


def remember_change(month, changes, message):
    st.session_state.impact = (month, changes)
    st.session_state.notice = message
    st.rerun()


def edits(db, model, days, month, roster):
    st.header("Edit & repair")
    day = st.selectbox("Roster date", days, format_func=date.isoformat)
    stamp = day.isoformat()
    rule = st.selectbox("Roster duty", list(model.rules), format_func=model.rule_name)
    if rule is not None:
        selected = sorted(employee for d, r, employee in roster if (d, r) == (stamp, rule))
        with st.form(f"slot_{stamp}_{rule}_{selected}"):
            employees = st.multiselect("Assigned employees", list(model.employees), default=selected,
                                       format_func=lambda key: model.employees[key]["name"])
            save = st.form_submit_button("Save assignment")
        if save:
            _, changes = edit_slot(db, month, stamp, rule, employees)
            remember_change(month, changes, "Assignment saved and validated.")

    st.subheader("Targeted repair")
    st.caption("Review changes for the selected date. Existing valid assignments stay in place.")
    repairs(db, model, month, roster, day, "manual")


def repairs(db, model, month, roster, day, key):
    stamp = day.isoformat()
    removals = {row for row in roster if row[0] == stamp and model.hard_reasons(day, row[2])}
    additions = repair_day(model, day, roster - removals)
    if not additions and not removals:
        st.info("No safe additions or unavailable assignments to remove for this date.")
        return
    show_table([
        {"Action": action, "Date": stamp, "Duty": model.rule_name(rule),
         "Employee": names(model, [employee])}
        for action, changes in (("Remove unavailable", removals), ("Add", additions))
        for _, rule, employee in sorted(changes)
    ])
    after = (roster - removals) | additions
    checked = validate(model, [day], after)
    gaps = [coverage_row(model, slot) for slot in checked.coverage.values() if slot.gap]
    if gaps:
        st.warning("These coverage gaps would remain after applying the proposed changes.")
        show_table(gaps)
    if st.button("Apply suggested changes", key=f"apply_{key}"):
        old = validate(model, [day], roster)
        save_assignments(db, month, roster, after)
        remember_change(month, coverage_changes(old, checked), "Suggested changes applied and validated.")


def demo(db, model, days, month, roster, report):
    st.header("December change demo")
    if month != DEMO_MONTH:
        st.info("Choose December 2026 in the sidebar.")
        return
    case = st.radio("Scenario", ["Single resource", "Multi-resource"], horizontal=True)
    single = case == "Single resource"
    stamp, employee = (SINGLE_DAY, SINGLE_EMPLOYEE) if single else (MULTI_DAY, MULTI_EMPLOYEE)
    day = date.fromisoformat(stamp)
    # Display the configured name so the controls are consistent with the data.
    if employee not in model.employees:
        st.info("The scenario employee was removed. Reset the demo to restore the seed.")
        return
    name = names(model, [employee])
    st.write(f"**{stamp} · {name}**")
    st.caption("Single resource: two Fern & Finch duties lose their primary. "
               "Multi-resource: Copper Kite Customer Support needs two people on this date.")
    if model.absences.get((stamp, employee)):
        st.info(f"{name} · {model.absences[stamp, employee]}")
    elif st.button(f"Mark {name} unavailable"):
        save_config(db, "absences", None, {"employee": employee, "day": stamp, "kind": "Unavailable"})
        checked = validate(Model(db), days, roster)
        remember_change(month, coverage_changes(report, checked), f"{name} marked unavailable.")
    brand = 1 if single else 11
    focus = [slot for slot in report.coverage.values()
             if slot.day == stamp and model.rules[slot.rule]["brand"] == brand]
    show_table([coverage_row(model, slot) for slot in focus])
    daily = [row for row in issue_rows(model, report) if row["Date"] == stamp]
    if daily:
        st.subheader("Issues on this date")
        show_table(daily)
    st.subheader("Suggested changes")
    repairs(db, model, month, roster, day, "demo")


def main():
    if "database" not in st.session_state:
        st.session_state.database = demo_database()
    db = st.session_state.database
    st.title("Smart Roster Management System")
    st.caption("Fictional Datastraw assessment demo · Changes are private to this Streamlit session.")
    selected = st.sidebar.date_input(
        "Roster month (pick any date)", date(2026, 12, 1),
        min_value=date(2000, 1, 1), max_value=date(2100, 12, 31),
    )
    month = selected.strftime("%Y-%m")
    days = month_days(month)
    page = st.sidebar.radio("Workspace", [
        "Roster views", "Conflicts", "Edit & repair", "Configuration", "December change demo", "Downloads",
    ])
    if st.sidebar.button("Reset fictional demo",
                         help="Discards all edits and rosters in this session."):
        db.close()
        st.session_state.database = demo_database()
        st.session_state.pop("impact", None)
        st.session_state.notice = "Fictional data reset. Generate a fresh draft."
        st.rerun()
    model = Model(db)
    roster = assignments(db, month)
    saved = db.execute("SELECT finalized FROM rosters WHERE month = ?", (month,)).fetchone()
    if saved is not None:
        replace = st.sidebar.checkbox("Allow replacing this month's roster",
                                      help="Generating again replaces manual edits for this month.",
                                      key=f"replace_{month}")
    else:
        replace = True
    if st.sidebar.button("Generate monthly draft", disabled=not replace):
        draft, _ = generate(model, days)
        save_assignments(db, month, roster, draft)
        st.session_state.pop("impact", None)
        st.session_state.notice = f"Generated {month}."
        st.rerun()

    if notice := st.session_state.pop("notice", None):
        st.success(notice)
    report = validate(model, days, roster)
    if saved is not None:
        status = "Invalid draft" if report.blockers else "Finalized" if saved["finalized"] else "Valid draft"
        slots_with_gaps = sum(bool(slot.gap) for slot in report.coverage.values())
        for column, label, value in zip(st.columns(4),
            ("Roster status", "Slots with gaps", "Blocking issues", "Preference warnings"),
            (status, slots_with_gaps, len(report.blockers), len(report.issues) - len(report.blockers))
        ):
            column.metric(label, value)
        if st.sidebar.button("Finalize roster", disabled=bool(report.blockers) or bool(saved["finalized"]),
                             help="Resolve all blocking issues before finalizing."):
            if finalize(db, month):
                st.rerun()
        show_impact(model, month)
    elif page != "Configuration":
        st.info(f"Generate a monthly draft for {month} to open this view.")
        return

    if page == "Configuration":
        def on_saved(message):
            checked = validate(Model(db), days, roster)
            remember_change(month, coverage_changes(report, checked) if saved is not None else [], message)

        configuration(db, model, selected, on_saved)
    elif page == "Roster views":
        coverage_view(model, days, report)
    elif page == "Conflicts":
        st.header("Conflicts and warnings")
        if report.issues:
            show_table(issue_rows(model, report))
        else:
            st.success("All required coverage is met. No blocking issues or preference warnings.")
    elif page == "Edit & repair":
        edits(db, model, days, month, roster)
    elif page == "December change demo":
        demo(db, model, days, month, roster, report)
    else:
        exports(model, days, report, status, month)


if __name__ == "__main__":
    main()
