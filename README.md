# Smart Roster Management System

A Python and Streamlit roster planner for a fictional Datastraw assessment scenario. It generates a monthly client-coverage draft, shows each employee's schedule, and validates schedule or configuration changes before an operator finalizes the roster.

## Run locally

Install Python **3.12** and run these commands from the project directory. The app opens at http://localhost:8501.

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m streamlit run app.py
```

**Bash**

```bash
python3.12 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
./.venv/bin/python -m unittest discover -s tests -v
./.venv/bin/python -m streamlit run app.py
```

The scheduler tests use the standard library. The Streamlit smoke tests exercise the entry point when the dependencies are installed. No environment variables or credentials are required.

## Try the December sample

1. Keep the roster month at December 2026 and click **Generate monthly draft**. The baseline has **671 assignments**, **744 brand-process-day coverage rows**, **zero blocking issues**, and **zero preference warnings**.
2. In **Roster views**, pick **Brand** and **Fern & Finch**. On Sunday 6 December and Christmas Day, Customer Support stays open while Abandoned Cart Conversions closes.
3. In **December change demo → Single resource**, mark **Asha Naik** unavailable on 10 December. Both Fern & Finch duties drop to **0/1** valid coverage. Review the removals and **Riya Bose** additions, then click **Apply suggested changes**.
4. Switch to **Multi-resource** and mark **Diya Sen** unavailable on 11 December. Copper Kite Customer Support drops from **2/2** to **1/2**. The suggested repair replaces Diya with **Ritu More**. The 2-person minimum is a date-specific override.
5. Use **Finalize roster** once the draft has zero blocking issues. **Downloads** provides the client roster, employee calendar, configuration exports, and conflicts when present. Invalid exports carry **Invalid draft** in the status field and filename.

The [demo video script](docs/demo-script.md) has the full walkthrough. To repeat the run, click **Reset fictional demo** and generate a fresh draft.

## Approach and architecture

- **SQLite** owns the data. Configuration includes pods and their leads, employees, brands, processes, brand-process rules, employee allocations, weekly offs, public holidays, absences, and date-specific minimums. A roster has a month, a finalization flag, and unique date–rule–employee assignments.
- **Python** loads a read-only scheduling snapshot. Each day, the generator considers mandatory work with the smallest available candidate pool first. It prefers people whose preferred off is not on that day, then core over backup, then lower employee IDs. Equal-priority duties use ascending rule IDs. It assigns only to the minimum and checks block compatibility with duties already placed that day.
- **Validation** builds a row for every date and configured rule. It checks whether the process is open, whether each person is authorized and available, and whether their otherwise valid assignments overlap incompatibly. Each conflicting overlap is excluded from coverage on both sides. A gap compares the minimum with the number of distinct valid people. The report lists affected duties, people, eligible allocations and reasons. A comparison of before and after reports can expose changes across brands.
- **Streamlit** provides views, configuration, drafts, conflict review, manual edits and downloads. Pandas formats tables and CSVs from the current validated result. Roster edits replace one duty on one date. Configuration edits keep stored assignments and reopen finalized months for review. Explicitly enabling regeneration replaces the selected month's assignments.
- **Targeted repair** tries additions for a single date. Each candidate is checked against the entire day's roster. A suggestion must fill part of a gap and leave every existing valid assignment valid. The app previews the removal of unavailable assignments for that date and the safe additions together. Applying the preview requires an operator click.

| File | Responsibility |
| --- | --- |
| `app.py` | Streamlit entry point, roster views, editing, validation results, change demo and exports |
| `settings.py` | Configuration forms for the SQLite tables |
| `data.py` | Schema, foreign keys, configuration writes and roster transactions |
| `scheduler.py` | Operating rules, eligibility, generation, validation, repair and finalization |
| `seed.py` | Repeatable fictional sample |
| `tests/` | Scheduler, data and Streamlit workflow checks |

## Sample staffing and assumptions

All names and staffing arrangements are fictional. The December seed has **32 employees, 12 brands, 4 pods, 4 processes and 24 brand-process rules**. **10 of 12 brands (83.3%)** have one core employee assigned to both processes. Copper Kite has **3** regular assignees: Diya Sen and Om Verma share Customer Support, while Naina Kulkarni covers NDR. Orbit Pantry has **2** regular assignees split across Customer Support and Retention. A backup allocation confers authorization without adding to core headcount.

| Pod | Lead | Coverage and relief responsibilities |
| --- | --- | --- |
| Harbor | Kavya Rao | Oversees Fern & Finch, Clay Harbor and Cloud Thimble, and coordinates pod relief |
| Grove | Aman Gill | Oversees Citrus Lane, Moss Loom and Cedar Loop, and coordinates pod relief |
| Summit | Sia Kapoor | Oversees Paper Current, Kind Kettle and Copper Kite, and can back up Copper Kite |
| Orchard | Zoya Dutt | Oversees Bloom Parcel, Saffron Tide and Orbit Pantry, and can back up Orbit Pantry |

There are **15 regular assignees, 13 additional cross-trained backups and 4 leads**, two of whom are also authorized backups. **27 employees** receive client work in the baseline. The other five appear with pod duty or relief reserve on available days. Ritu More is eligible across Copper Kite and Fern & Finch and appears as the proposed Copper Kite replacement after Diya's absence.

- **Client calendars and employee calendars are independent.** A process can open every day, close on public holidays, or close on Sundays and public holidays. Its date override changes the minimum on an otherwise open day, with zero closing the duty for that date. Closure on a configured holiday or Sunday takes precedence. The seed includes Christmas Day. Operators configure any other holidays.
- **Availability is day-level.** A fixed weekly off, unavailability record, planned leave or approved comp-off blocks all client work that day. A planned-leave entry is treated as approved for this demo. A preferred off is soft and generates a warning when valid work is assigned. The employee calendar shows public holidays even when work is scheduled.
- **Four blocks approximate daytime capacity**, in local time: 09:00–11:00, 11:00–13:00, 13:00–15:00, and 15:00–17:00. Separate blocks can be worked on the same day. Inside a block, two duties are compatible only when they belong to the same brand and use the same nonblank shared queue. The operator uses that queue only when the combined load fits one block. The all-days policy sets operating dates. Each duty still has a configured work block.
- **Pod duty / relief reserve** is an employee-calendar status for an available employee without client work. It covers coordination, training or standby in the sample and contributes zero to client minimums. There are no separate pod task shifts.
- **Database references are enforced.** To remove a record referenced by roster assignments or configuration, resolve the references first. Removing an allocation is allowed while assignments exist. The saved assignments are then displayed as unauthorized wherever applicable.
- **Session storage is temporary.** The app creates an in-memory SQLite database per Streamlit WebSocket session. Widget interactions and script reruns keep it. A full browser reload, a new tab or session, server reboot or redeploy, or **Reset fictional demo** returns to the seed. Streamlit Community Cloud provides no guaranteed durable shared database in this setup. Download CSVs before ending the session if you need to keep a copy. [Streamlit Session State documentation](https://docs.streamlit.io/develop/api-reference/caching-and-state/st.session_state)

## Tell Us How You Think

### 1. How did you model employees, brands, processes, pods, and their relationships?

Employees and brands each reference a pod. A pod may reference one of its employees as the lead. A rule connects a brand and process and stores its operating policy, minimum, and work block. Allocations join employees to rules with a Core or Backup role. A person can be authorized for multiple rules and brands. Weekly offs and absences are employee facts, and holiday and minimum override tables supply calendar facts.

### 2. How do you generate a roster and check the constraints?

Generate a candidate list for each operating duty, sorted by how many authorized people are available. Place enough available people to meet the minimum when block compatibility allows it. Run the same validator used by edits and finalization. It counts only distinct authorized, available, compatible people and surfaces open gaps and missed preferences.

### 3. How do you handle single-resource and multi-resource brands?

Both use the same rule and allocation model. A sole core employee can cover multiple processes via separate blocks or a shared compatible queue. Multi-resource brands can split allocations by process, share allocations, and raise the minimum to require distinct people. Backup eligibility is explicit in both cases.

### 4. What happens when the sole employee is unavailable on a required day?

The absence invalidates that person's existing entries for the date. On 10 December, Asha Naik's absence reduces both Fern & Finch duties to zero valid staff. The repair preview proposes removing Asha's invalid entries and assigning Riya Bose to both compatible duties. If no available, compatible backup exists, the missing coverage stays visible.

### 5. How do you handle conflicting requirements and insufficient staffing?

An ineligible person, hard absence or incompatible overlap creates a blocking issue and receives no coverage credit. Missing coverage remains visible with required, valid and eligible staff plus a reason. The operator can review and export an invalid draft. Finalization requires zero blockers. Soft preference warnings allow finalization.

### 6. What did you automate, and what stays under human control? Why?

The app automates generation, coverage checks, impact comparisons and add-only repair suggestions. The operator owns staffing rules, manual changes, repair approval and finalization. They can inspect the effects of an absence and confirm that the replacement makes sense operationally.

### 7. What would you change at twice the team and brand count?

Measure generation, validation and UI rendering at the larger size. I would reuse date-level validation for small changes, index relational lookups, and paginate the larger coverage tables. For a shared team deployment I would add a durable database, authentication and an audit log for configuration revisions, roster edits and approvals.

### 8. What would you improve first with one more week?

I would add bounded search for difficult gaps, including reviewable swaps. Today a proposed addition must preserve every existing valid assignment. A limited search could move a worker and backfill the old duty, with the same validator checking the full result before the operator sees an option.

## Limitations

Greedy scheduling is deterministic and can leave work uncovered even when a different arrangement could cover it. Repairs can add coverage and exclude hard-unavailable assignments on a selected date. They do not automatically move valid workers between duties. The work-block model is an estimate and does not model hourly demand, fairness targets, overtime, overnight shifts or labour compliance. Finalization is an in-session review state. Later edits reopen a draft.

## Publish on GitHub and deploy

1. Sign in to GitHub as `thexplorer01` and create an empty **public** repository named `smart-roster-management-system`. Leave GitHub's README, license and gitignore initialization unchecked.
2. From the project folder run the same Git commands in PowerShell or Bash. Review the staged filenames before committing.

```text
git init -b main
git add .gitignore README.md requirements.txt app.py data.py scheduler.py seed.py settings.py docs/demo-script.md tests/test_scheduler.py tests/test_app.py
git diff --cached --name-only
git commit -m "Build Smart Roster Management System"
git remote add origin https://github.com/thexplorer01/smart-roster-management-system.git
git remote -v
git push -u origin main
```

3. Sign in to [Streamlit Community Cloud](https://share.streamlit.io/) with GitHub access. Choose **Create app → Yup, I have an app**. Enter repository `thexplorer01/smart-roster-management-system`, branch `main` and main file path `app.py`.
4. In **Advanced settings**, choose Python **3.12**, save, and deploy. `requirements.txt` is at the repository root. No secrets are needed.
5. Open the URL Streamlit assigns in a signed-out window. Generate the December draft and check the baseline, the absence demo, and the CSV downloads before sharing the actual URL.

Official instructions: [Publish local code to GitHub](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github) · [Deploy on Streamlit Community Cloud](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)
