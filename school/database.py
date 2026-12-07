"""MongoDB constraints, source migration, and field-for-field verification."""

from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone

from pymongo import ASCENDING
from pymongo.errors import OperationFailure

from .fixtures import TABLE_COLUMNS, open_source

BASELINE = "school_explorer_baseline"
DEMO = "school_explorer_demo"
DEMO_GRADE_BASE = 1_000_000
ID = {"bsonType": "int", "minimum": 1}
STRING = {"bsonType": "string", "minLength": 1}
LETTER = {"bsonType": "string", "minLength": 1, "maxLength": 1, "pattern": "^[A-Z]$"}


def strict_object(properties):
    return {
        "bsonType": "object",
        "required": list(properties),
        "additionalProperties": False,
        "properties": properties,
    }


grade_fields = {"gradeId": ID, "grade": LETTER}
SCHEMAS = {
    "students": {"$jsonSchema": strict_object({
        "_id": ID, "firstName": STRING, "lastName": STRING,
        "email": STRING, "phoneNumber": STRING,
    })},
    "courses": {"$jsonSchema": strict_object({
        "_id": ID, "courseName": STRING, "credits": {"bsonType": "int", "minimum": 0},
    })},
    "enrollments": {"$and": [
        {"$jsonSchema": strict_object({
            "_id": ID, "studentId": ID, "courseId": ID,
            "enrollmentDate": {"bsonType": "date"},
            "grades": {"bsonType": "array", "items": strict_object(grade_fields)},
        })},
        {"$expr": {"$cond": [
            {"$isArray": "$grades"},
            {"$let": {
                "vars": {"ids": {"$map": {
                    "input": "$grades", "as": "entry", "in": "$$entry.gradeId",
                }}},
                "in": {"$eq": [{"$size": "$grades"}, {"$size": {"$setUnion": ["$$ids", []]}}]},
            }},
            False,
        ]}},
    ]},
}


def create_collections(db):
    for collection, validator in SCHEMAS.items():
        db.create_collection(collection, validator=validator, validationLevel="strict")
    db.enrollments.create_index([("studentId", ASCENDING), ("courseId", ASCENDING)],
                                name="by_student_course")
    db.enrollments.create_index([("courseId", ASCENDING), ("studentId", ASCENDING)],
                                name="by_course_student")
    db.enrollments.create_index("grades.gradeId", name="unique_grade_id", unique=True,
                                partialFilterExpression={"grades.gradeId": {"$exists": True}})


def migrate(db, source):
    """Insert into collections created for this run."""
    create_collections(db)
    if source.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("The source contains an orphan reference.")
    grades_by_enrollment = defaultdict(list)
    for grade_id, enrollment_id, grade in source.execute("SELECT * FROM Grades ORDER BY GradeID"):
        grades_by_enrollment[enrollment_id].append({"gradeId": grade_id, "grade": grade})
    db.students.insert_many([
        {"_id": sid, "firstName": first, "lastName": last, "email": email, "phoneNumber": phone}
        for sid, first, last, email, phone in source.execute("SELECT * FROM Students")
    ])
    db.courses.insert_many([
        {"_id": cid, "courseName": course, "credits": credits}
        for cid, course, credits in source.execute("SELECT * FROM Courses")
    ])
    db.enrollments.insert_many([
        {"_id": eid, "studentId": sid, "courseId": cid,
         "enrollmentDate": datetime.fromisoformat(enrolled).replace(tzinfo=timezone.utc),
         "grades": grades_by_enrollment[eid]}
        for eid, sid, cid, enrolled in source.execute("SELECT * FROM Enrollments")
    ])


def verify_migration(db, source):
    students = [
        (row["_id"], row["firstName"], row["lastName"], row["email"], row["phoneNumber"])
        for row in db.students.find().sort("_id")
    ]
    courses = [(row["_id"], row["courseName"], row["credits"]) for row in db.courses.find().sort("_id")]
    enrollments, grades = [], []
    for row in db.enrollments.find().sort("_id"):
        enrollments.append((row["_id"], row["studentId"], row["courseId"],
                            row["enrollmentDate"].date().isoformat()))
        grades += [(grade["gradeId"], row["_id"], grade["grade"]) for grade in row["grades"]]
    counts = {}
    for table, rows in zip(TABLE_COLUMNS, (students, courses, enrollments, sorted(grades))):
        ordered_by = TABLE_COLUMNS[table][0]
        expected = [tuple(row) for row in source.execute(f"SELECT * FROM {table} ORDER BY {ordered_by}")]
        if rows != expected:
            raise ValueError(f"MongoDB data differ from source table {table}.")
        counts[table] = len(rows)
    return counts


def seed_pair(client, *, small=False):
    with closing(open_source(small=small)) as source:
        for name in (BASELINE, DEMO):
            migrate(client[name], source)
        return verify_migration(client[BASELINE], source)


def write_grade(db, enrollment_id, grade):
    """Record one grade for a previously ungraded enrollment.

    The enrollment predicate makes simultaneous requests atomic, and the
    reserved ID makes an exact retry after a lost response safe.
    """
    entry = {"gradeId": DEMO_GRADE_BASE + enrollment_id, "grade": grade}
    recorded = db.enrollments.update_one(
        {"_id": enrollment_id, "grades": {"$size": 0}},
        {"$push": {"grades": entry}},
    )
    if recorded.modified_count:
        return entry, True
    row = db.enrollments.find_one({"_id": enrollment_id}, {"grades": 1})
    if row is None:
        raise LookupError("Enrollment not found.")
    if entry in row["grades"]:
        return entry, False
    raise ValueError("This enrollment already has a grade. Refresh to see its current state.")


def run_index_experiment(db):
    """Measure an identical query with and without its supporting index."""
    coll = db["enrollments"]
    limit, course = 12_000, 17
    coll.insert_many([
        {"_id": i, "courseId": i % 300 + 1, "studentId": i % 700 + 1}
        for i in range(1, limit + 1)
    ])
    predicate = {"courseId": course}

    def measure():
        explain = db.command("explain", {"find": coll.name, "filter": predicate}, verbosity="executionStats")
        execution = explain["executionStats"]
        plan = explain["queryPlanner"]["winningPlan"]
        stages = []

        def visit(node):
            if isinstance(node, dict):
                if "stage" in node:
                    stages.append(node["stage"])
                for value in node.values():
                    visit(value)
            elif isinstance(node, list):
                for child in node:
                    visit(child)

        visit(plan.get("queryPlan", plan))
        return {
            "stages": stages, "returned": execution["nReturned"],
            "docsExamined": execution["totalDocsExamined"],
            "keysExamined": execution["totalKeysExamined"],
        }

    before = measure()
    coll.create_index([("courseId", ASCENDING), ("studentId", ASCENDING)], name="by_course_student")
    after = measure()
    if before["returned"] != after["returned"] or after["docsExamined"] >= before["docsExamined"]:
        raise OperationFailure("Index experiment did not reproduce the expected plan.")
    return {
        "documents": limit, "filter": predicate, "before": before, "after": after,
        "index": "by_course_student",
    }
