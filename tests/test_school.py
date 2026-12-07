"""Regression checks against an actual isolated MongoDB instance."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import csv
import io
import json
from unittest import TestCase
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

from fastapi.testclient import TestClient
from pymongo.errors import DuplicateKeyError, OperationFailure

from run import managed_mongo, prepare
from school.api import create_app
from school.database import BASELINE, DEMO, DEMO_GRADE_BASE


class SchoolIntegration(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.resources = ExitStack()
        cls.addClassCleanup(cls.resources.close)
        cls.mongo, _ = cls.resources.enter_context(managed_mongo())
        counts, cases, benchmark = prepare(cls.mongo)
        cls.http = cls.resources.enter_context(
            TestClient(create_app(cls.mongo, counts, cases, benchmark), base_url="http://127.0.0.1")
        )

    def test_fixture_counts_and_index_measurement(self):
        model = self.http.get("/api/model?enrollment_id=1002").json()
        self.assertEqual(model["counts"], {"Students": 24, "Courses": 8, "Enrollments": 96, "Grades": 108})
        self.assertEqual(model["queryCases"], 248)
        self.assertEqual(len(model["documents"]["enrollments"]["grades"]), 2)
        self.assertEqual(len(model["source"]["Grades"]), 2)
        before, after = model["benchmark"]["before"], model["benchmark"]["after"]
        self.assertEqual((before["returned"], after["returned"]), (40, 40))
        self.assertEqual((before["docsExamined"], after["docsExamined"]), (12_000, 40))
        self.assertIn("IXSCAN", after["stages"])

    def test_roster_distinguishes_repeat_and_handles_empty_course(self):
        summary = self.http.get("/api/courses/201/roster").json()["course"]
        self.assertEqual(summary["enrollments"], summary["students"] + 1)
        empty = self.http.get("/api/courses/208/roster").json()
        self.assertEqual(empty["course"]["enrollments"], 0)
        self.assertEqual(empty["rows"], [])
        self.assertEqual(self.http.get("/api/courses/999/roster").status_code, 404)

    def test_repeated_enrollment_grades_have_separate_ids(self):
        result = self.http.get("/api/students/101/grades?course_id=201").json()
        self.assertEqual([row["enrollmentId"] for row in result["rows"]], [1001, 1004])
        first, later = result["rows"]
        self.assertTrue(first["grades"])
        self.assertEqual(later["grades"], [])
        self.assertIn("enrollmentId", later)

    def test_export_and_query_evidence_match_filtered_results(self):
        roster = self.http.get("/api/courses/201/roster?status=pending").json()["rows"]
        csv_result = self.http.get("/api/courses/201/export?status=pending")
        self.assertEqual(csv_result.status_code, 200)
        self.assertIn("course-201-pending.csv", csv_result.headers["content-disposition"])
        exported = list(csv.DictReader(io.StringIO(csv_result.content.decode("utf-8-sig"))))
        self.assertEqual([int(row["Enrollment ID"]) for row in exported], [row["enrollmentId"] for row in roster])
        evidence = self.http.get("/api/evidence/pending_grades?identifier=201").json()
        self.assertEqual(roster, evidence["rows"])
        self.assertTrue(evidence["matchesSource"])

    def test_frontend_write_is_atomic_and_retries_are_idempotent(self):
        url = "/api/enrollments/1004/grade"
        original = self.http.get("/api/courses/201/roster?status=pending").json()
        with self.assertRaises(DuplicateKeyError):
            original_id = self.mongo[DEMO].enrollments.find_one({"_id": 1001})["grades"][0]["gradeId"]
            self.mongo[DEMO].enrollments.update_one({"_id": 1004}, {"$push": {"grades": {
                "gradeId": original_id, "grade": "B",
            }}})
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(lambda _: self.http.post(url, json={"grade": "A"}), range(2)))
            self.assertEqual(sorted(response.status_code for response in responses), [200, 201])
            self.assertEqual(self.http.post(url, json={"grade": "C"}).status_code, 409)
            after = self.http.get("/api/courses/201/roster?status=pending").json()
            self.assertEqual(after["course"]["pending"], original["course"]["pending"] - 1)
            self.assertEqual(after["course"]["students"], original["course"]["students"])
            self.assertEqual(after["course"]["enrollments"], original["course"]["enrollments"])
            self.assertNotIn(1004, [row["enrollmentId"] for row in after["rows"]])
            self.assertEqual(self.http.get("/api/enrollments/1004").json()["grades"],
                             [{"grade": "A", "gradeId": DEMO_GRADE_BASE + 1004}])
            baseline = self.mongo[BASELINE].enrollments.find_one({"_id": 1004})
            self.assertEqual(baseline["grades"], [])
        finally:
            self.mongo[DEMO].enrollments.update_one({"_id": 1004}, {"$pull": {"grades": {
                "gradeId": DEMO_GRADE_BASE + 1004,
            }}})

    def test_invalid_grades_and_duplicate_array_ids_are_rejected(self):
        collection = self.mongo[DEMO].enrollments
        original = collection.find_one({"_id": 1001})
        same_id = {"gradeId": original["grades"][0]["gradeId"], "grade": "C"}
        with self.assertRaises(OperationFailure) as failure:
            collection.update_one({"_id": 1001}, {"$push": {"grades": same_id}})
        self.assertEqual(failure.exception.code, 121)
        with self.assertRaises(OperationFailure) as failure:
            collection.update_one({"_id": 1004}, {"$push": {"grades": {"gradeId": 8999, "grade": "A\n"}}})
        self.assertEqual(failure.exception.code, 121)
        invalid = self.http.post("/api/enrollments/1004/grade", json={"grade": "PASS"})
        self.assertEqual(invalid.status_code, 422)
        cross_site = self.http.post("/api/enrollments/1004/grade", json={"grade": "A"},
                                    headers={"Origin": "http://example.test"})
        self.assertEqual(cross_site.status_code, 403)

    @patch.dict("os.environ", {"SCHOOL_AI_BASE_URL": "", "SCHOOL_AI_MODEL": ""})
    def test_english_queries_and_ambiguous_students(self):
        baseline = self.http.get("/api/courses/201/roster?status=pending").json()["rows"]
        for question in [
            "Who is still ungraded in NoSQL Databases?",
            "Show me the ungraded students enrolled in NoSQL Databases",
            "Which grades are missing for NoSQL Databases?",
            "List enrollments awaiting marks in NoSQL Databases.",
        ]:
            with self.subTest(question=question):
                answer = self.http.post("/api/ask", json={"question": question}).json()
                self.assertEqual(answer["state"], "ok")
                self.assertEqual(answer["kind"], "pending_grades")
                self.assertEqual(answer["rows"], baseline)
        for question, kind in [
            ("Which courses is student 101 enrolled in?", "student_courses"),
            ("What grades did student 101 get in NoSQL Databases?", "student_grades"),
            ("Who is taking NoSQL Databases?", "course_roster"),
        ]:
            with self.subTest(question=question):
                answer = self.http.post("/api/ask", json={"question": question}).json()
                self.assertEqual(answer["state"], "ok")
                self.assertEqual(answer["kind"], kind)
        question = "Which classes has Alex Morgan taken?"
        ambiguous = self.http.post("/api/ask", json={"question": question}).json()
        self.assertEqual(ambiguous["state"], "clarify")
        self.assertEqual([row["id"] for row in ambiguous["choices"][0]["options"]], [101, 102])
        resolved = self.http.post("/api/ask", json={"question": question, "student_id": 102}).json()
        self.assertEqual(resolved["student"]["id"], 102)
        for unsupported in ("Add grade A to enrollment 1004", "What does baking soda do?"):
            answer = self.http.post("/api/ask", json={"question": unsupported}).json()
            self.assertEqual(answer["state"], "unsupported")

    @patch.dict("os.environ", {"SCHOOL_AI_BASE_URL": "https://provider.example/v1", "SCHOOL_AI_MODEL": "test"})
    @patch("school.assistant.urlopen")
    def test_optional_provider_and_fallback(self, urlopen):
        response = MagicMock()
        response.read.return_value = json.dumps({"choices": [
            {"message": {"content": '{"intent":"pending_grades"}'}},
        ]}).encode()
        urlopen.return_value.__enter__.return_value = response
        payload = {"question": "Which grades are missing in NoSQL Databases?"}
        live = self.http.post("/api/ask", json=payload).json()
        self.assertEqual(live["engine"], "model_api")
        sent = json.loads(urlopen.call_args.args[0].data)
        self.assertNotIn("NoSQL Databases", sent["messages"][1]["content"])
        for failure in (
            URLError("offline"),
            HTTPError("https://provider.example/v1/chat/completions", 429, "Too Many Requests", {}, None),
        ):
            with self.subTest(failure=type(failure).__name__):
                urlopen.side_effect = failure
                offline = self.http.post("/api/ask", json=payload).json()
                self.assertEqual(offline["engine"], "local_fallback")
                self.assertEqual(live["rows"], offline["rows"])
