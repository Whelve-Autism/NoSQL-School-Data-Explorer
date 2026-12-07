"""Reusable, parameterized MongoDB aggregations and independent SQL comparisons."""

from contextlib import closing
from enum import StrEnum
import json
import re

from .fixtures import open_source


class Query(StrEnum):
    STUDENT_COURSES = "student_courses"
    STUDENT_GRADES = "student_grades"
    COURSE_ROSTER = "course_roster"
    PENDING_GRADES = "pending_grades"


class Status(StrEnum):
    ALL = "all"
    RECORDED = "recorded"
    PENDING = "pending"


LABELS = {
    Query.STUDENT_COURSES: "Student enrollments",
    Query.STUDENT_GRADES: "Student grades in a course",
    Query.COURSE_ROSTER: "Course roster",
    Query.PENDING_GRADES: "Enrollments without grades",
}

FIELD_MAP = [
    {"source": "Students", "target": "students", "fields": [
        ["StudentID", "_id"], ["FirstName", "firstName"], ["LastName", "lastName"],
        ["Email", "email"], ["PhoneNumber", "phoneNumber"],
    ]},
    {"source": "Courses", "target": "courses", "fields": [
        ["CourseID", "_id"], ["CourseName", "courseName"], ["Credits", "credits"],
    ]},
    {"source": "Enrollments", "target": "enrollments", "fields": [
        ["EnrollmentID", "_id"], ["StudentID", "studentId"],
        ["CourseID", "courseId"], ["EnrollmentDate", "enrollmentDate"],
    ]},
    {"source": "Grades", "target": "enrollments.grades[]", "fields": [
        ["GradeID", "grades[].gradeId"], ["Grade", "grades[].grade"],
        ["EnrollmentID", "Parent enrollment document _id"],
    ]},
]

STUDENT_QUERIES = (Query.STUDENT_COURSES, Query.STUDENT_GRADES)
PERSON = {"firstName": 1, "lastName": 1}
COURSE = {"courseName": 1, "credits": 1}


def pipeline(kind, identifier, course_id=None, status=Status.ALL):
    student_query = kind in STUDENT_QUERIES
    predicate = {"studentId" if student_query else "courseId": identifier}
    if kind == Query.STUDENT_GRADES:
        if course_id is None:
            raise ValueError("Choose a course to view the student's grades.")
        predicate["courseId"] = course_id
    if kind == Query.PENDING_GRADES or status == Status.PENDING:
        predicate["grades.0"] = {"$exists": False}
    elif status == Status.RECORDED:
        predicate["grades.0"] = {"$exists": True}

    result_fields = {
        "_id": 0, "enrollmentId": "$_id", "studentId": 1, "courseId": 1,
        "date": {"$dateToString": {"format": "%Y-%m-%d", "date": "$enrollmentDate", "timezone": "UTC"}},
        "gradeCount": {"$size": "$grades"},
    }
    if student_query:
        related = "courses"
        result_fields.update(courseName="$related.courseName", credits="$related.credits")
    else:
        related = "students"
        result_fields["studentName"] = {"$concat": ["$related.firstName", " ", "$related.lastName"]}
    if kind == Query.STUDENT_GRADES:
        result_fields["grades"] = {"$sortArray": {"input": "$grades", "sortBy": {"gradeId": 1}}}

    return [
        {"$match": predicate},
        {"$sort": {"enrollmentDate": 1, "_id": 1}},
        {"$lookup": {
            "from": related, "localField": "courseId" if student_query else "studentId",
            "foreignField": "_id", "as": "related",
        }},
        {"$unwind": "$related"},
        {"$project": result_fields},
    ]


def run_query(db, kind, identifier, course_id=None, status=Status.ALL):
    return list(db.enrollments.aggregate(pipeline(kind, identifier, course_id, status), maxTimeMS=3000))


def sql_query(source, kind, identifier, course_id=None, status=Status.ALL):
    student_query = kind in STUDENT_QUERIES
    params = [identifier]
    where = ["e.StudentID = ?" if student_query else "e.CourseID = ?"]
    if kind == Query.STUDENT_GRADES:
        where.append("e.CourseID = ?")
        params.append(course_id)
    if kind == Query.PENDING_GRADES or status == Status.PENDING:
        where.append("NOT EXISTS (SELECT 1 FROM Grades g WHERE g.EnrollmentID = e.EnrollmentID)")
    elif status == Status.RECORDED:
        where.append("EXISTS (SELECT 1 FROM Grades g WHERE g.EnrollmentID = e.EnrollmentID)")

    common = """
        SELECT e.EnrollmentID AS enrollmentId, e.StudentID AS studentId, e.CourseID AS courseId,
               e.EnrollmentDate AS date,
               (SELECT COUNT(*) FROM Grades g WHERE g.EnrollmentID = e.EnrollmentID) AS gradeCount,
    """
    join = (
        "c.CourseName AS courseName, c.Credits AS credits "
        "FROM Enrollments e JOIN Courses c ON c.CourseID = e.CourseID "
        if student_query else
        "s.FirstName || ' ' || s.LastName AS studentName "
        "FROM Enrollments e JOIN Students s ON s.StudentID = e.StudentID "
    )
    statement = common + join + "WHERE " + " AND ".join(where) + " ORDER BY e.EnrollmentDate, e.EnrollmentID"
    rows = [dict(row) for row in source.execute(statement, params)]
    if kind == Query.STUDENT_GRADES:
        for row in rows:
            row["grades"] = [dict(g) for g in source.execute(
                "SELECT GradeID AS gradeId, Grade AS grade FROM Grades WHERE EnrollmentID = ? ORDER BY GradeID",
                (row["enrollmentId"],),
            )]
    return rows


def verify_queries(db, source):
    checked = 0
    for sid, in source.execute("SELECT StudentID FROM Students"):
        for kind, course_id in [
            (Query.STUDENT_COURSES, None),
            *((Query.STUDENT_GRADES, cid) for cid, in source.execute("SELECT CourseID FROM Courses")),
        ]:
            if run_query(db, kind, sid, course_id) != sql_query(source, kind, sid, course_id):
                raise ValueError(f"Query mismatch for {kind}, student {sid}, course {course_id}.")
            checked += 1
    for cid, in source.execute("SELECT CourseID FROM Courses"):
        for kind, status in [
            *((Query.COURSE_ROSTER, status) for status in Status),
            (Query.PENDING_GRADES, Status.PENDING),
        ]:
            if run_query(db, kind, cid, status=status) != sql_query(source, kind, cid, status=status):
                raise ValueError(f"Query mismatch for {kind}, course {cid}, status {status}.")
            checked += 1
    return checked


def student_public(row):
    return {"id": row["_id"], "name": f'{row["firstName"]} {row["lastName"]}'}


def course_public(row):
    return {"id": row["_id"], "name": row["courseName"], "credits": row["credits"]}


def search_students(db, term=""):
    term = term.strip()
    rows = db.students.find({}, PERSON).sort([("lastName", 1), ("firstName", 1), ("_id", 1)])
    words = term.casefold().split()
    return [
        student_public(row) for row in rows
        if all(word in f'{row["firstName"]} {row["lastName"]} {row["_id"]}'.casefold() for word in words)
    ]


def totals_stage(group_id):
    return {"$group": {
        "_id": group_id, "students": {"$addToSet": "$studentId"},
        "enrollments": {"$sum": 1},
        "graded": {"$sum": {"$cond": [{"$gt": [{"$size": "$grades"}, 0]}, 1, 0]}},
        "gradeRecords": {"$sum": {"$size": "$grades"}},
    }}


def with_counts(course, counts):
    enrollments, graded = counts.get("enrollments", 0), counts.get("graded", 0)
    return {
        **course, "students": len(counts.get("students", [])),
        "enrollments": enrollments, "graded": graded, "pending": enrollments - graded,
        "gradeRecords": counts.get("gradeRecords", 0),
    }


def course_roster(db, course, status):
    # Both facets consume the same enrollment documents, even during a grade write.
    cid = course["id"]
    kind = Query.PENDING_GRADES if status == Status.PENDING else Query.COURSE_ROSTER
    view = next(db.enrollments.aggregate([
        {"$match": {"courseId": cid}},
        {"$facet": {"totals": [totals_stage(None)], "rows": pipeline(kind, cid, status=status)}},
    ], maxTimeMS=3000))
    return {"course": with_counts(course, next(iter(view["totals"]), {})),
            "status": status, "rows": view["rows"]}


def overview(db):
    totals = {row["_id"]: row for row in db.enrollments.aggregate([totals_stage("$courseId")], maxTimeMS=3000)}
    courses = [
        with_counts(course_public(row), totals.get(row["_id"], {}))
        for row in db.courses.find({}, COURSE).sort("_id")
    ]
    return {
        "students": db.students.count_documents({}), "courseCount": len(courses),
        "enrollments": sum(row["enrollments"] for row in courses),
        "graded": sum(row["graded"] for row in courses),
        "pending": sum(row["pending"] for row in courses),
        "gradeRecords": sum(row["gradeRecords"] for row in courses),
        "courses": courses,
    }


def enrollment_detail(db, eid):
    row = db.enrollments.find_one({"_id": eid})
    if row is None:
        raise LookupError("Enrollment not found.")
    student = db.students.find_one({"_id": row["studentId"]}, PERSON)
    course = db.courses.find_one({"_id": row["courseId"]}, COURSE)
    return {
        "id": eid, "date": row["enrollmentDate"].date().isoformat(),
        "student": student_public(student), "course": course_public(course),
        "grades": sorted(row["grades"], key=lambda entry: entry["gradeId"]),
    }


def as_mongosh(db_name, kind, identifier, course_id=None, status=Status.ALL):
    stages = json.dumps(pipeline(kind, identifier, course_id, status), indent=2)
    return f'db.getSiblingDB("{db_name}").enrollments.aggregate({stages}).toArray()'


def model_example(db, eid, *, small=False):
    enrollment = db.enrollments.find_one({"_id": eid})
    if enrollment is None:
        raise LookupError("Baseline enrollment not found.")
    sid, cid = enrollment["studentId"], enrollment["courseId"]
    with closing(open_source(small=small)) as source:
        relational = {
            "Students": dict(source.execute("SELECT * FROM Students WHERE StudentID = ?", (sid,)).fetchone()),
            "Courses": dict(source.execute("SELECT * FROM Courses WHERE CourseID = ?", (cid,)).fetchone()),
            "Enrollments": dict(source.execute(
                "SELECT * FROM Enrollments WHERE EnrollmentID = ?", (eid,)
            ).fetchone()),
            "Grades": [dict(row) for row in source.execute(
                "SELECT * FROM Grades WHERE EnrollmentID = ? ORDER BY GradeID", (eid,)
            )],
        }
        ids = [{"id": row["EnrollmentID"], "date": row["EnrollmentDate"]} for row in source.execute(
            "SELECT * FROM Enrollments WHERE StudentID = ? AND CourseID = ? ORDER BY EnrollmentDate",
            (sid, cid),
        )]
    return {
        "enrollmentId": eid, "relatedEnrollments": ids, "source": relational,
        "documents": {
            "students": db.students.find_one({"_id": sid}),
            "courses": db.courses.find_one({"_id": cid}),
            "enrollments": {
                **enrollment, "enrollmentDate": enrollment["enrollmentDate"].date().isoformat(),
            },
        },
        "fieldMap": FIELD_MAP,
    }


def match_entities(question, choices, kind):
    """Match explicit IDs or complete fixture names, preserving ambiguous matches."""
    lowered = question.casefold()
    id_pattern = rf"\b{kind}\b(?:\s*(?:id|number|no\.?|#|:))?\s*(\d+)"
    ids = {int(value) for value in re.findall(id_pattern, lowered)}
    if not ids:
        present = {int(value) for value in re.findall(r"(?<!\d)\d{1,9}(?!\d)", lowered)}
        ids = present & {row["id"] for row in choices}
    if ids:
        return [row for row in choices if row["id"] in ids]
    return [row for row in choices if re.search(rf"(?<![a-z0-9]){re.escape(row['name'].casefold())}(?![a-z0-9])", lowered)]
