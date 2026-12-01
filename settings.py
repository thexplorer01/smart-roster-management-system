"""Configuration forms shared across the SQLite tables."""
from datetime import date
import sqlite3

import streamlit as st

from data import ABSENCE_TYPES, COLUMNS, POLICIES, WEEKDAYS, rows, save_config

TABLES = {
    "Pods and leads": "pods", "Employees": "employees", "Brands": "brands",
    "Processes": "processes", "Brand-process rules": "rules", "Allocations": "allocations",
    "Weekly offs": "weekly_offs", "Public holidays": "holidays", "Availability and leave": "absences",
    "Date-specific staffing": "overrides",
}
REFERENCES = {
    "lead": "employees", "employee": "employees", "pod": "pods", "brand": "brands",
    "process": "processes", "rule": "rules",
}
LABELS = {
    "lead": "Pod lead", "day": "Date", "minimum": "Minimum staffing",
    "block": "Work block (1–4)", "queue": "Shared queue (blank for incompatible)",
}


def configuration(db, model, selected_day, on_saved):
    st.header("Configuration")
    label = st.selectbox("Configuration table", list(TABLES))
    table = TABLES[label]
    records = {row["id"]: row for row in rows(db, table)}

    def display_reference(field, value):
        if value is None:
            return "None"
        if field == "rule":
            return model.rule_name(value)
        return getattr(model, REFERENCES[field])[value]["name"]

    def display_value(field, value):
        if field in REFERENCES:
            return display_reference(field, value)
        return WEEKDAYS[value] if field == "weekday" else value

    if records:
        st.dataframe([
            {LABELS.get(field, field.replace("_", " ").capitalize()): display_value(field, value)
             for field, value in row.items() if field != "id"}
            for row in records.values()
        ], hide_index=True, width="stretch")
    selection = st.selectbox(
        "Record", [None, *records],
        format_func=lambda key: "Add new record" if key is None else " · ".join(
            str(display_value(field, records[key][field])) for field in COLUMNS[table]
            if field in {"name", "employee", "brand", "process", "rule", "day", "weekday"}
        ), key=f"record_{table}",
    )
    existing = records.get(selection, {})
    if table == "pods" and not existing:
        st.caption("Create the pod first, add employees, then edit the pod to select its lead.")
    choices = {"policy": POLICIES, "role": ("Core", "Backup"), "weekday": tuple(range(7))}
    choices["kind"] = ABSENCE_TYPES if table == "absences" else ("Fixed", "Preferred")

    with st.form(f"config_{table}_{selection}"):
        values = {}
        for field in COLUMNS[table]:
            field_label = LABELS.get(field, field.capitalize())
            if field in REFERENCES:
                options = list(getattr(model, REFERENCES[field]))
                if field == "lead":
                    options = [None, *(key for key, employee in model.employees.items()
                                       if employee["pod"] == selection)]
                values[field] = st.selectbox(
                    field_label, options,
                    index=options.index(existing[field]) if field in existing else 0,
                    format_func=lambda key, f=field: display_reference(f, key),
                )
            elif field in choices:
                options = choices[field]
                values[field] = st.selectbox(
                    field_label, options, index=options.index(existing[field]) if field in existing else 0,
                    format_func=(WEEKDAYS.__getitem__ if field == "weekday" else str),
                )
            elif field == "day":
                value = date.fromisoformat(existing[field]) if existing else selected_day
                values[field] = st.date_input(field_label, value, min_value=date(2000, 1, 1),
                                             max_value=date(2100, 12, 31)).isoformat()
            elif field in {"minimum", "block"}:
                low = 0 if field == "minimum" and table == "overrides" else 1
                values[field] = st.number_input(field_label, low, 4 if field == "block" else 100,
                                                existing.get(field, 1))
            else:
                values[field] = st.text_input(field_label, existing.get(field, "")).strip()
        missing_reference = any(values[field] is None for field in values
                                if field in REFERENCES and field != "lead")
        save = st.form_submit_button("Save configuration", disabled=missing_reference)
        remove = st.form_submit_button("Delete record") if existing else False
    if missing_reference:
        st.info("Add the referenced records before saving.")
    if save or remove:
        try:
            save_config(db, table, selection, None if remove else values)
        except (sqlite3.IntegrityError, ValueError) as error:
            st.error(f"Configuration could not be saved. Check for duplicate or referenced records. {error}")
        else:
            on_saved("Configuration updated. Existing assignments were preserved.")
