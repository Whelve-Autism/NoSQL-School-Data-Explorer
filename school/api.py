"""FastAPI routes for the local workbench."""

from contextlib import closing
from enum import StrEnum
from pathlib import Path
from typing import Annotated
import csv
import io

from fastapi import FastAPI, HTTPException, Response
from fastapi import Path as ApiPath
from fastapi import Query as ApiQuery
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .assistant import classify
from .database import BASELINE, DEMO, write_grade
from .fixtures import open_source
from .queries import (
    COURSE, LABELS, PERSON, STUDENT_QUERIES, Query, Status, as_mongosh, course_public, course_roster,
    enrollment_detail, match_entities, model_example, overview, run_query, search_students,
    sql_query, student_public,
)


class Dataset(StrEnum):
    BASELINE = "baseline"
    DEMO = "demo"


ID = Annotated[int, ApiPath(ge=1, le=2_147_483_647)]
QueryID = Annotated[int, ApiQuery(ge=1, le=2_147_483_647)]
STATIC = Path(__file__).with_name("static")


class GradeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    grade: Annotated[str, Field(min_length=1, max_length=1, pattern="^[A-Z]$")]


class QuestionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: Annotated[str, Field(min_length=1, max_length=280)]
    student_id: Annotated[int, Field(ge=1, le=2_147_483_647)] | None = None
    course_id: Annotated[int, Field(ge=1, le=2_147_483_647)] | None = None


def create_app(client, counts, cases, benchmark, *, small=False):
    app = FastAPI(
        title="School Data Explorer",
        description="Local teaching dataset for school enrollment and grade queries.",
        docs_url=None,
    )
    baseline, demo = client[BASELINE], client[DEMO]
    app.mount("/assets", StaticFiles(directory=STATIC), name="assets")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    def require_student(sid):
        person = demo.students.find_one({"_id": sid}, PERSON)
        if person is None:
            raise HTTPException(404, "Student not found.")
        return student_public(person)

    def require_course(cid):
        row = demo.courses.find_one({"_id": cid}, COURSE)
        if row is None:
            raise HTTPException(404, "Course not found.")
        return course_public(row)

    def course_query(status):
        return Query.PENDING_GRADES if status == Status.PENDING else Query.COURSE_ROSTER

    @app.middleware("http")
    async def require_same_origin_for_browser_posts(request, call_next):
        if request.method == "POST":
            origin = request.headers.get("origin")
            server = f"{request.url.scheme}://{request.url.netloc}"
            if (origin and origin != server) or request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}:
                return Response(status_code=403)
        return await call_next(request)

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(STATIC / "index.html")

    @app.get("/docs", include_in_schema=False)
    def explorer_docs():
        page = get_swagger_ui_html(
            openapi_url=app.openapi_url,
            title="School Data Explorer API",
            swagger_favicon_url="/assets/icon.png",
        ).body.decode("utf-8")
        page = page.replace(
            "</head>",
            '<link rel="stylesheet" href="/assets/winter.css">'
            '<script type="module" src="/assets/winter.js"></script></head>',
            1,
        ).replace(
            "<body>",
            '<body class="api-docs"><div class="api-theme-controls">'
            '<button class="snow-toggle" type="button" data-snow-toggle aria-label="Winter effects" hidden>'
            '<span aria-hidden="true">❄&#xfe0e;</span></button></div>',
            1,
        )
        return HTMLResponse(page)

    @app.get("/api/overview")
    def get_overview():
        return overview(demo)

    @app.get("/api/students")
    def get_students(q: Annotated[str, ApiQuery(max_length=100)] = ""):
        return search_students(demo, q)

    @app.get("/api/students/{student_id}/courses")
    def get_student_courses(student_id: ID):
        return {
            "student": require_student(student_id),
            "rows": run_query(demo, Query.STUDENT_COURSES, student_id),
        }

    @app.get("/api/students/{student_id}/grades")
    def get_student_grades(student_id: ID, course_id: QueryID):
        return {
            "student": require_student(student_id), "course": require_course(course_id),
            "rows": run_query(demo, Query.STUDENT_GRADES, student_id, course_id),
        }

    @app.get("/api/courses/{course_id}/roster")
    def get_course_roster(course_id: ID, status: Status = Status.ALL):
        return course_roster(demo, require_course(course_id), status)

    @app.get("/api/courses/{course_id}/export", response_class=Response)
    def export_course(course_id: ID, status: Status = Status.ALL):
        require_course(course_id)
        rows = run_query(demo, course_query(status), course_id, status=status)
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(["Enrollment ID", "Student ID", "Student name", "Course ID", "Enrollment date",
                         "Grade records", "Status"])
        for row in rows:
            name = row["studentName"]
            if name.lstrip().startswith(("=", "+", "-", "@")):
                name = "'" + name
            writer.writerow([
                row["enrollmentId"], row["studentId"], name, row["courseId"], row["date"],
                row["gradeCount"], "Recorded" if row["gradeCount"] else "Pending",
            ])
        return Response(
            "\ufeff" + output.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="course-{course_id}-{status.value}.csv"'},
        )

    @app.get("/api/enrollments/{enrollment_id}")
    def get_enrollment(enrollment_id: ID):
        try:
            return enrollment_detail(demo, enrollment_id)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.post("/api/enrollments/{enrollment_id}/grade")
    def add_grade(enrollment_id: ID, body: GradeInput, response: Response):
        try:
            entry, created = write_grade(demo, enrollment_id, body.grade)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        response.status_code = 201 if created else 200
        return {"entry": entry, "created": created, "enrollment": enrollment_detail(demo, enrollment_id)}

    @app.get("/api/model")
    def get_model(enrollment_id: QueryID = 1004):
        try:
            result = model_example(baseline, enrollment_id, small=small)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        current = demo.enrollments.find_one({"_id": enrollment_id})
        result.update(
            counts=counts, queryCases=cases, benchmark=benchmark, currentGrades=current["grades"],
            baseline=BASELINE, demo=DEMO,
        )
        return result

    @app.get("/api/evidence/{kind}")
    def evidence(kind: Query, identifier: QueryID, course_id: QueryID | None = None,
                 status: Status = Status.ALL, dataset: Dataset = Dataset.DEMO):
        if kind in STUDENT_QUERIES:
            require_student(identifier)
            if kind == Query.STUDENT_GRADES:
                if course_id is None:
                    raise HTTPException(422, "A course ID is required for this query.")
                require_course(course_id)
        else:
            require_course(identifier)
        if kind == Query.PENDING_GRADES:
            status = Status.PENDING
        db = baseline if dataset == Dataset.BASELINE else demo
        rows = run_query(db, kind, identifier, course_id, status)
        with closing(open_source(small=small)) as source:
            source_rows = sql_query(source, kind, identifier, course_id, status)
        return {
            "kind": kind, "label": LABELS[kind], "database": db.name,
            "rows": rows, "matchesSource": rows == source_rows,
            "command": as_mongosh(db.name, kind, identifier, course_id, status),
        }

    @app.post("/api/ask")
    def ask(body: QuestionInput):
        students = search_students(demo)
        courses = [course_public(row) for row in demo.courses.find({}, COURSE).sort("_id")]
        kind, engine = classify(body.question, students + courses)
        if kind == "unsupported":
            return {
                "state": "unsupported", "engine": engine,
                "message": "Try asking about student enrollments, a student's grades, a course roster, or missing grades.",
            }
        kind = Query(kind)
        need_student = kind in STUDENT_QUERIES
        need_course = kind != Query.STUDENT_COURSES

        def choose(choices, entity, identifier, required):
            if not required:
                return None, None
            if identifier is not None:
                matches = [row for row in choices if row["id"] == identifier]
                if not matches:
                    raise HTTPException(404, f"{entity.capitalize()} not found.")
            else:
                matches = match_entities(body.question, choices, entity)
            if len(matches) == 1:
                return matches[0], None
            return None, {"entity": entity, "options": matches or choices, "ambiguous": len(matches) > 1}

        student, pick_student = choose(students, "student", body.student_id, need_student)
        course, pick_course = choose(courses, "course", body.course_id, need_course)
        choices = [pick for pick in (pick_student, pick_course) if pick is not None]
        if choices:
            return {"state": "clarify", "engine": engine, "label": LABELS[kind], "choices": choices,
                    "student": student, "course": course}
        identifier = student["id"] if need_student else course["id"]
        course_id = course["id"] if kind == Query.STUDENT_GRADES else None
        return {
            "state": "ok", "engine": engine, "kind": kind, "label": LABELS[kind],
            "student": student, "course": course, "rows": run_query(demo, kind, identifier, course_id),
        }

    return app
