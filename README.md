<div align="center">

# School Data Explorer

**MongoDB · FastAPI · Python · JavaScript**

A NoSQL coursework project that migrates a relational school database into MongoDB,
preserves separate course attempts, and makes the data explorable through a browser workbench.

[System overview](#system-overview) · [Schema mapping](#schema-mapping) · [Quick start](#quick-start) · [Verification](#verification) · [Team](#team)

</div>

## System overview

**Which enrollments still have no recorded grades?** The project follows this question from the original relational tables through migration, MongoDB queries, and the interactive demonstration.

[![Overall workflow: relational source, MongoDB model, query interaction, and verification](docs/figures/overall-work.png)](docs/figures/overall-work.png)

The workflow connects source-to-document migration and query verification to the browser interface. The dataset is synthetic and reproducible.

[View full-size diagram](docs/figures/overall-work.png) · [Editable PowerPoint](docs/diagrams/overall-work.pptx)

## Schema mapping

[![Schema mapping from four relational tables to three MongoDB collections, with separate course attempts](docs/figures/schema-mapping.png)](docs/figures/schema-mapping.png)

Four relational tables become three collections: students, courses, and enrollments. Each enrollment references its student and course and embeds its own grade records. Original identifiers are preserved, and enrollment dates become BSON dates.

An earlier attempt and a retake can share the same student and course IDs while keeping different enrollment IDs. An empty grades array marks an enrollment awaiting a grade.

[View full-size diagram](docs/figures/schema-mapping.png) · [Editable PowerPoint](docs/diagrams/schema-mapping.pptx)

## Features

| Area | What the project demonstrates |
| --- | --- |
| Migration | PyMongo bulk inserts, identifier mapping, BSON dates, and embedded grade arrays |
| Core queries | Student courses, student grades in a course, course rosters, and enrollments without grades |
| Browser workbench | Student search, course filters, enrollment details, and grade recording with refreshed results |
| Query evidence | Inspect the MongoDB query and its results, or run the corresponding query in mongosh |
| Model lab | Compare the relational source with MongoDB documents and inspect the index experiment |
| Natural-language routing | An English local intent classifier selects a preset read-only query; a model API adapter is optional |
| Practical extras | Filtered CSV export, interactive API documentation, and a Christmas-themed interface with continuous snowfall |

## Quick start

### Prerequisites

- Python 3.11 or newer.
- A MongoDB server executable, `mongod`, on `PATH` or configured through `SCHOOL_MONGOD`.
- MongoDB Shell, `mongosh`, for the optional shell walkthrough.

The project was verified on Apple Silicon macOS with MongoDB 9.0.8. MongoDB binaries are installed separately.

```bash
git clone https://github.com/Whelve-Autism/NoSQL-School-Data-Explorer.git
cd NoSQL-School-Data-Explorer
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run.py serve
```

If MongoDB is not on `PATH`, set its executable path before starting:

```bash
export SCHOOL_MONGOD="/absolute/path/to/mongod"
export SCHOOL_MONGOSH="/absolute/path/to/mongosh"
.venv/bin/python run.py serve
```

Open the [workbench](http://127.0.0.1:8765) or the [API explorer](http://127.0.0.1:8765/docs). In VS Code, the **School Explorer: Start** task runs the same launcher.

The launcher starts an isolated local MongoDB process on port 27028 and uses a temporary data directory. Stop it with **Ctrl+C**. Each new launch restores the original fixture. Use `--web-port` and `--mongo-port` if the defaults are busy.

### Demonstration walkthrough

1. Open **Courses → NoSQL Databases → Awaiting grades**. The original fixture returns enrollments **1068, 1012, and 1004**.
2. Open **View query evidence** to inspect the filter and returned records.
3. Open enrollment **1004** and record grade **A**. The pending list now contains **1068 and 1012**.
4. Open student **101** and select course **201**. Compare the earlier attempt with the retake.
5. Open **Model lab** to inspect the original documents, migration checks, and index experiment.

### Run the query in mongosh

Keep the workbench running and use a second terminal:

```bash
.venv/bin/python run.py shell --query pending_grades --id 201 --print-query
```

Add `--baseline` to query the unchanged fixture. Without it, the shell reads the mutable demonstration database. Run `run.py shell` without a query for an interactive shell.

The pending-grade condition checks the first array element:

```javascript
db.enrollments.find({
  courseId: 201,
  "grades.0": { $exists: false }
}).sort({ enrollmentDate: 1, _id: 1 })
```

The collection validator requires a grades array, so this condition identifies empty arrays. The application's full aggregation pipeline is in [school/queries.py](school/queries.py).

## Verification

```bash
.venv/bin/python run.py verify
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s tests -v
```

The verification command checks source fields against MongoDB, compares query results with SQLite, and runs a separate index experiment. `verify --small` uses the two-student teaching fixture.

| Check | Recorded result |
| --- | --- |
| Source data | 24 students, 8 courses, 96 enrollments, and 108 grade records |
| Field-by-field migration | All 236 source rows verified |
| SQL/MongoDB query comparisons | 248 matching cases |
| Integration tests | 8 passed |
| Index experiment | Documents examined reduced from 12,000 to 40; both plans returned the same 40 records |

Results were reproduced on **7 December 2026**. The index experiment uses its own 12,000-document collection. The 248 query comparisons are separate from the 236 source rows.

[Verification output](docs/verification/verify.json) · [Integration-test output](docs/verification/tests.txt) · [Test environment](docs/verification/environment.json)

## Natural-language queries

The bundled English classifier runs locally and supports four intents: student courses, student grades in a course, course rosters, and pending grades. Ambiguous names prompt the user to select an ID.

For a Chat Completions-compatible provider, configure `SCHOOL_AI_BASE_URL` with its API prefix, `SCHOOL_AI_MODEL`, and, when required, `SCHOOL_AI_API_KEY` in the launch environment. The adapter classifies the question into a preset read-only intent. It masks recognised fixture names and identifiers before sending the question; database documents and query results stay local. Provider errors fall back to the local classifier. An API key is not required for the default demonstration.

## Code guide

| Path | Purpose |
| --- | --- |
| [run.py](run.py) | Start the app, manage the isolated MongoDB process, verify data, and launch mongosh |
| [school/source.sql](school/source.sql) and [school/fixtures.py](school/fixtures.py) | Relational schema and deterministic synthetic dataset |
| [school/database.py](school/database.py) | Validators, migration, grade recording, and index measurement |
| [school/queries.py](school/queries.py) | MongoDB pipelines and SQLite query comparisons |
| [school/api.py](school/api.py) and [school/assistant.py](school/assistant.py) | API routes and natural-language intent routing |
| [school/static/](school/static/) | Browser interface and winter effects |
| [tests/test_school.py](tests/test_school.py) | Integration checks for queries, writes, validation, exports, and routing |
| [docs/](docs/) | Framework diagrams, editable diagram sources, and verification records |

## Team

| Member | Project responsibilities |
| --- | --- |
| Xinkang Fan | SQLite-to-MongoDB migration and enrollment aggregation pipelines |
| Shuo Wang | Relational model and field mapping to MongoDB documents |
| Denghao Gu | Sample data and retake and missing-grade scenarios |
| Mingjun Yin | Course-roster interface and API integration |
| Junhao Zhang | SQL/MongoDB result comparisons and demonstration preparation |

The team shares the schema, migration, query, and demonstration work. All student records shown by the application are synthetic.
