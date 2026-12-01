"""Repeatable fictional sample. Importing this module does not change a database."""
from data import POLICIES, connect

DEMO_MONTH = "2026-12"
SINGLE_DAY = "2026-12-10"
MULTI_DAY = "2026-12-11"
SINGLE_EMPLOYEE = 1
MULTI_EMPLOYEE = 11

EMPLOYEES = (
    "Asha Naik", "Rohan Shetty", "Meera Joshi", "Kabir Shah", "Tara Menon",
    "Nikhil Rao", "Ira Desai", "Dev Patel", "Leena Das", "Vikram Sane",
    "Diya Sen", "Om Verma", "Naina Kulkarni", "Neil Roy", "Maya Iyer",
    "Riya Bose", "Jay Malhotra", "Sara Pai", "Kunal Bhat", "Neha Sethi",
    "Arun Kale", "Anya Suri", "Adil Khan", "Mira Shah", "Ravi Nair",
    "Ishaan Mehta", "Pooja Patil", "Kavya Rao", "Aman Gill", "Sia Kapoor",
    "Zoya Dutt", "Ritu More",
)

PODS = ("Harbor", "Grove", "Summit", "Orchard")
BRANDS = (
    "Fern & Finch", "Clay Harbor", "Citrus Lane", "Moss Loom", "Paper Current",
    "Kind Kettle", "Bloom Parcel", "Saffron Tide", "Cloud Thimble", "Cedar Loop",
    "Copper Kite", "Orbit Pantry",
)
# Brand pods also match the primary's pod in this sample.
BRAND_PODS = (1, 1, 2, 2, 3, 3, 4, 4, 1, 2, 3, 4)


def demo_database():
    db = connect()
    with db:
        db.executemany("INSERT INTO pods(name) VALUES (?)", ((name,) for name in PODS))
        employee_pods = (*BRAND_PODS[:10], 3, 3, 3, 4, 4,
                         *BRAND_PODS, 1, 2, 3, 4, 3)
        db.executemany("INSERT INTO employees(name, pod) VALUES (?, ?)",
                       zip(EMPLOYEES, employee_pods, strict=True))
        db.executemany("UPDATE pods SET lead=? WHERE id=?",
                       zip(range(28, 32), range(1, 5)))
        db.executemany("INSERT INTO brands(name, pod) VALUES (?, ?)", zip(BRANDS, BRAND_PODS))
        db.executemany("INSERT INTO processes(name) VALUES (?)", (
            ("Customer Support",), ("Abandoned Cart Conversions",), ("Retention",), ("NDR",),
        ))

        def add_rule(brand, process, policy, minimum, block, queue, core, backup):
            rule = db.execute(
                "INSERT INTO rules(brand, process, policy, minimum, block, queue) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (brand, process, POLICIES[policy], minimum, block, queue),
            ).lastrowid
            db.executemany("INSERT INTO allocations(employee, rule, role) VALUES (?, ?, ?)",
                           [(e, rule, "Core") for e in core] + [(e, rule, "Backup") for e in backup])
            return rule

        for brand in range(1, 11):
            add_rule(brand, 1, (brand - 1) % 3, 1, 1, "Inbox", [brand], [15 + brand])
            process = 2 + (brand - 1) % 3
            # Fern & Finch combines two compatible queues on normal weekdays.
            block, queue = (1, "Inbox") if brand == 1 else (2, "")
            add_rule(brand, process, 2, 1, block, queue, [brand], [15 + brand])

        copper_support = add_rule(11, 1, 0, 1, 1, "", [11, 12], [26, 30, 32])
        add_rule(11, 4, 1, 1, 2, "", [13], [26, 30, 32])
        add_rule(12, 1, 1, 1, 1, "", [14], [27, 31])
        add_rule(12, 3, 2, 1, 2, "", [15], [27, 31])
        db.executemany("INSERT INTO overrides(rule, day, minimum) VALUES (?, ?, ?)",
                       [(copper_support, MULTI_DAY, 2), (copper_support, "2026-12-18", 2)])
        db.execute("INSERT INTO holidays(day, name) VALUES ('2026-12-25', 'Christmas Day')")
        for employee in range(1, 33):
            weekday = (employee - 1) % 7 if employee <= 15 else (employee + 2) % 7
            # Brand backups get hard offs on a different day from their primary.
            if 16 <= employee <= 25:
                weekday = (employee - 15) % 7
            db.execute("INSERT INTO weekly_offs(employee, weekday, kind) VALUES (?, ?, 'Fixed')",
                       (employee, weekday))
        db.execute("INSERT INTO weekly_offs(employee, weekday, kind) VALUES (6, 3, 'Preferred')")
        db.executemany("INSERT INTO absences(employee, day, kind) VALUES (?, ?, ?)", [
            (13, "2026-12-09", "Planned leave"),
            (3, "2026-12-08", "Approved comp-off"),
        ])
        # Ritu is also authorized for another brand, with a different work block.
        db.execute("INSERT INTO allocations(employee, rule, role) VALUES (32, 2, 'Backup')")
    return db
