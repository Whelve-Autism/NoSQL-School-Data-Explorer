"""Deterministic relational source data for the assignment."""

from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
import sqlite3

SCHEMA_PATH = Path(__file__).with_name("source.sql")

NAMES = [
    ("Alex", "Morgan"), ("Alex", "Morgan"), ("Amira", "Patel"),
    ("Ben", "Walsh"), ("Chloe", "Chen"), ("Daniel", "Murphy"),
    ("Eimear", "Kelly"), ("Felix", "Andersen"), ("Grace", "Lin"),
    ("Hannah", "Reed"), ("Isla", "Shah"), ("Jamie", "O'Neill"),
    ("Kai", "Santos"), ("Lena", "Rossi"), ("Maya", "Khan"),
    ("Noah", "Ryan"), ("Olivia", "Tan"), ("Priya", "Singh"),
    ("Quinn", "Brooks"), ("Ravi", "Mehta"), ("Sofia", "Garcia"),
    ("Theo", "Wilson"), ("Uma", "Ibrahim"), ("Wei", "Zhou"),
]
COURSES = [
    (201, "NoSQL Databases", 5), (202, "Web Development", 5),
    (203, "Data Structures", 5), (204, "Computer Networks", 5),
    (205, "Software Engineering", 10), (206, "Applied Statistics", 5),
    (207, "Cloud Computing", 5), (208, "Data Ethics", 5),
]
TABLE_COLUMNS = {
    "Students": ("StudentID", "FirstName", "LastName", "Email", "PhoneNumber"),
    "Courses": ("CourseID", "CourseName", "Credits"),
    "Enrollments": ("EnrollmentID", "StudentID", "CourseID", "EnrollmentDate"),
    "Grades": ("GradeID", "EnrollmentID", "Grade"),
}


def open_source(*, small=False):
    db = sqlite3.connect(":memory:")
    try:
        db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        students = [
            (101 + i, first, last, f"student{101 + i}@school.example", f"+1-202-555-{100+i:04}")
            for i, (first, last) in enumerate(NAMES[:2] if small else NAMES)
        ]
        courses = COURSES[:1] if small else COURSES
        enrollments, grades = small_fixture() if small else full_fixture()
        for table, rows in zip(TABLE_COLUMNS, (students, courses, enrollments, grades)):
            params = ", ".join("?" for _ in TABLE_COLUMNS[table])
            db.executemany(f"INSERT INTO {table} VALUES ({params})", rows)
        db.commit()
        db.row_factory = sqlite3.Row
        return db
    except Exception:
        db.close()
        raise


def small_fixture():
    enrollments = [
        (1001, 101, 201, "2026-09-07"),
        (1004, 101, 201, "2026-11-16"),
        (1005, 102, 201, "2026-09-08"),
    ]
    grades = [(5001, 1001, "B"), (5002, 1005, "A")]
    return enrollments, grades


def full_fixture():
    enrollments, grades = [], []
    for student in range(len(NAMES)):
        for slot, course_offset in enumerate((0, 1, 3, 5)):
            i = student * 4 + slot
            course_id = 201 + (student + course_offset) % 7
            enrolled = date(2026, 9, 7) + timedelta(days=(student + slot) % 16)
            if i == 3:
                course_id, enrolled = 201, date(2026, 11, 16)
            enrollment_id = 1001 + i
            enrollments.append((enrollment_id, 101 + student, course_id, enrolled.isoformat()))
            if i % 8 != 3:
                letter = "ABBCD"[i % 5]
                grades.append((5001 + len(grades), enrollment_id, letter))
            if i % 4 == 1:
                grades.append((5001 + len(grades), enrollment_id, "BAC"[i % 3]))
    return enrollments, grades


def source_counts(*, small=False):
    with closing(open_source(small=small)) as db:
        return {table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in TABLE_COLUMNS}
