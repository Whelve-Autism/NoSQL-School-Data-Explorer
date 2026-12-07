
export const esc = (value = "") => String(value).replace(/[&<>"']/g, char => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[char]);

export const PROMPTS = [
  "Which enrollments still have no grades in NoSQL Databases?",
  "What grades did student 101 get in NoSQL Databases?",
  "Who is taking NoSQL Databases?",
  "Which courses is student 101 enrolled in?",
];
const ENGINES = {
  local_intent_model: "Local intent model",
  model_api: "Language model API",
  local_fallback: "Local model · provider unavailable",
  scope_guard: "Read-only assistant",
};

export function title(heading, description, actions = "") {
  return `<div class="page-heading"><div><h1>${esc(heading)}</h1>
    <p>${esc(description)}</p></div>${actions}</div>`;
}

function header(heading, description = "", actions = "") {
  return `<div class="panel-header"><div><h2>${esc(heading)}</h2>
    ${description ? `<p>${esc(description)}</p>` : ""}</div>${actions}</div>`;
}

function metric(number, label, warn = false) {
  return `<div class="metric${warn ? " warning" : ""}"><span>${esc(label)}</span><strong>${esc(number)}</strong></div>`;
}

function statusTag(count) {
  return count
    ? `<span class="tag">${count} ${count === 1 ? "grade" : "grades"}</span>`
    : `<span class="tag pending">No grade yet</span>`;
}

function courseProgress(course) {
  const percent = course.enrollments ? Math.round(course.graded / course.enrollments * 100) : 0;
  return `<div class="progress" aria-hidden="true"><span style="width:${percent}%"></span></div>
    <small class="progress-value">${course.graded} / ${course.enrollments} recorded</small>`;
}

function table(headings, rows, emptyTitle, emptyBody) {
  if (!rows.length) {
    return `<div class="empty"><strong>${esc(emptyTitle)}</strong>${esc(emptyBody)}</div>`;
  }
  return `<div class="table-wrap"><table><thead><tr>${headings.map(heading =>
    `<th scope="col">${esc(heading)}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table></div>`;
}

function sampleButtons(prompts) {
  return `<div class="prompt-list">${prompts.map(prompt => `<button class="prompt" type="button"
    data-action="sample" data-question="${esc(prompt)}">${esc(prompt)}</button>`).join("")}</div>`;
}

function enrollmentButton(id) {
  return `<button type="button" class="text-button nowrap" data-action="enrollment" data-id="${id}"
    aria-label="Open enrollment ${id}">#${id}</button>`;
}

function evidenceButton(kind, identifier, courseId = "", status = "all", dataset = "demo", label = "View query evidence") {
  return `<button type="button" class="button button-secondary" data-action="evidence" data-kind="${kind}"
    data-id="${identifier}" data-course="${courseId}" data-status="${status}" data-dataset="${dataset}">${esc(label)}</button>`;
}

function codeBlock(value) {
  const formatted = typeof value === "string" ? value : JSON.stringify(value, null, 2);
  return `<pre><code>${esc(formatted)}</code></pre>`;
}

function disclosure(label, body, open = false) {
  return `<details class="disclosure"${open ? " open" : ""}><summary>${esc(label)}</summary>${body}</details>`;
}

export function overviewView(data) {
  const percentage = data.enrollments ? Math.round(data.graded / data.enrollments * 100) : 0;
  return `<div class="stack">
    <section class="hero" aria-labelledby="overview-title">
      <div><h1 id="overview-title">Enrollment overview</h1>
      <p>Explore students, course rosters, and grade recording across the school.</p></div>
      <div class="hero-callout"><strong>${percentage}%</strong><span>of enrollments have a grade</span>
      <a href="#model">Inspect the database model</a></div>
    </section>
    <section class="metrics" aria-label="School totals">
      ${metric(data.students, "Students")}${metric(data.courseCount, "Courses")}
      ${metric(data.enrollments, "Enrollment records")}${metric(data.pending, "Awaiting grades", true)}
    </section>
    <div class="columns">
      <section class="panel">
        ${header("Course progress", "Recorded grades by enrollment", '<a class="inline-link" href="#courses">All courses</a>')}
        ${table(["Course", "Students", "Enrollments", "Grade progress"],
          data.courses.map(course => `<tr><th scope="row"><a href="#course/${course.id}">${esc(course.name)}</a>
            <small>Course ${course.id}</small></th><td>${course.students}</td>
            <td>${course.enrollments}</td><td>${courseProgress(course)}</td></tr>`))}
      </section>
      <div class="stack">
        <section class="panel">
          ${header("Ask the data", "Use a question to open a database view.")}
          <div class="panel-body">${sampleButtons(PROMPTS.slice(0, 3))}</div>
        </section>
        <section class="note-card"><h3>Student counts and enrollment counts</h3>
          <p>A student can enroll in the same course twice. Student counts use distinct IDs, and grade progress follows each enrollment.</p>
        </section>
      </div>
    </div>
  </div>`;
}

export function studentsView(students, term) {
  return `<div class="stack">
    ${title("Students", "Find a student by name or ID, then open their enrollment history.")}
    <form class="search-form" id="student-search">
      <label class="field">Student name or ID<input type="search" name="q" value="${esc(term)}"
        placeholder="For example, Alex Morgan or 101" maxlength="100"></label>
      <button class="button button-primary" type="submit">Search</button>
      ${term ? '<a class="button button-secondary" href="#students">Clear</a>' : ""}
    </form>
    <section class="panel">${header("Student directory", `${students.length} ${students.length === 1 ? "match" : "matches"}`)}
      ${table(["Student", "Student ID"], students.map(student => `<tr>
        <th scope="row"><a href="#student/${student.id}">${esc(student.name)}</a></th><td>#${student.id}</td></tr>`),
        "No matching students", "Try a different name or the complete student ID.")}
    </section></div>`;
}

export function studentView({student, rows}, selected, grades) {
  const courses = [...new Map(rows.map(r => [r.courseId, r.courseName])).entries()];
  return `<div class="stack">
    ${title(student.name, `Student #${student.id}`, '<a class="button button-secondary" href="#students">Student directory</a>')}
    <section class="panel">
      ${header("Enrollment history", `${rows.length} enrollment records across ${courses.length} distinct courses`,
        evidenceButton("student_courses", student.id))}
      ${table(["Course", "Enrollment", "Date", "Credits", "Grades"], rows.map(row => `<tr>
        <th scope="row"><a href="#course/${row.courseId}">${esc(row.courseName)}</a></th>
        <td>${enrollmentButton(row.enrollmentId)}</td><td class="nowrap">${row.date}</td>
        <td>${row.credits}</td><td>${statusTag(row.gradeCount)}</td></tr>`),
        "No enrollments", "No courses are linked to this student ID.")}
    </section>
    <section class="panel">
      ${header("Grades by course", "Inspect each attempt separately when a course was taken more than once.",
        grades ? evidenceButton("student_grades", student.id, selected) : "")}
      <div class="panel-body">
        <form class="search-form" id="student-grades" data-id="${student.id}">
          <label class="field">Course<select name="course" required>
            <option value="">Choose a course</option>
            ${courses.map(([id, name]) => `<option value="${id}"${id === selected ? " selected" : ""}>${esc(name)}</option>`).join("")}
          </select></label><button class="button button-primary" type="submit">Show grades</button>
        </form>
      </div>
      ${grades ? table(["Enrollment", "Date", "Grade records"], grades.rows.map(row =>
        `<tr><th scope="row">${enrollmentButton(row.enrollmentId)}</th><td>${row.date}</td>
          <td>${row.grades.length ? row.grades.map(grade => `<span class="tag">${esc(grade.grade)} · #${grade.gradeId}</span>`).join(" ")
            : statusTag(0)}</td></tr>`),
        "No enrollments for this course", "Choose another course to view its grade records.") : ""}
    </section></div>`;
}

export function coursesView(data) {
  return `<div class="stack">
    ${title("Courses", "Choose a course to inspect its roster and grade recording status.")}
    <div class="course-grid">${data.courses.map(course => `<a class="panel course-card" href="#course/${course.id}">
      <div class="course-meta"><small>Course ${course.id}</small><span class="tag neutral">${course.credits} credits</span></div>
      <h2>${esc(course.name)}</h2><small>${course.students} students · ${course.enrollments} enrollment records</small>
      ${courseProgress(course)}</a>`).join("")}</div></div>`;
}

export function rosterView({course, rows, status}) {
  const filter = (value, label) => `<a class="filter" href="#course/${course.id}?status=${value}"
    ${status === value ? 'aria-current="true"' : ""}>${label}</a>`;
  return `<div class="stack">
    ${title(course.name, `Course #${course.id} · ${course.credits} credits`,
      '<a class="button button-secondary" href="#courses">All courses</a>')}
    <section class="metrics" aria-label="Course totals">
      ${metric(course.students, "Distinct students")}${metric(course.enrollments, "Enrollment records")}
      ${metric(course.graded, "Have grades")}${metric(course.pending, "Awaiting grades", true)}
    </section>
    <section class="panel">
      ${header("Course roster", `${rows.length} ${rows.length === 1 ? "record" : "records"} in this view`,
        `<div class="controls">${evidenceButton(status === "pending" ? "pending_grades" : "course_roster", course.id, "", status)}
          <a class="button button-secondary" href="/api/courses/${course.id}/export?status=${status}" download>Export CSV</a></div>`)}
      <div class="panel-body"><nav class="filters" aria-label="Grade filter">
        ${filter("all", "All enrollments")}${filter("recorded", "Grades recorded")}${filter("pending", "Awaiting grades")}
      </nav></div>
      ${table(["Student", "Enrollment", "Date", "Grade records", "Record"], rows.map(row => `<tr>
        <th scope="row"><a href="#student/${row.studentId}">${esc(row.studentName)}</a><small>Student #${row.studentId}</small></th>
        <td class="nowrap">#${row.enrollmentId}</td><td class="nowrap">${row.date}</td><td>${statusTag(row.gradeCount)}</td>
        <td><button class="text-button" type="button" data-action="enrollment" data-id="${row.enrollmentId}"
          aria-label="Open enrollment ${row.enrollmentId}">View record</button></td></tr>`),
        course.enrollments ? "No records match this filter" : "No enrollments yet",
        course.enrollments ? "Choose a different grade filter." : "When a student enrolls, the record will appear here.")}
    </section></div>`;
}

export function modelView(model) {
  const enrollment = model.documents.enrollments;
  const cases = [[1001, "One grade"], [1002, "Multiple grades"], [1004, "Awaiting grade"]];
  const benchmark = model.benchmark;
  const greatest = Math.max(benchmark.before.docsExamined, benchmark.after.docsExamined);
  const benchRow = (label, result) => `<div class="benchmark-row"><div><strong>${label}</strong>
    <small style="display:block">${esc(result.stages.join(" / "))}</small></div>
    <div class="benchmark-bar" aria-hidden="true"><span style="width:${result.docsExamined / greatest * 100}%"></span></div>
    <strong>${result.docsExamined.toLocaleString()}</strong></div>`;
  return `<div class="stack">
    ${title("Model lab", "Follow a source row into MongoDB and inspect evidence from real queries.")}
    <section class="metrics" aria-label="Migration checks">
      ${metric(4, "Source tables")}${metric(Object.values(model.counts).reduce((a, b) => a + b, 0), "Rows verified")}
      ${metric(3, "MongoDB collections")}${metric(model.queryCases, "SQL query cases matched")}
    </section>
    <section class="panel">
      ${header("One enrollment in both models", `Baseline enrollment #${enrollment._id} · MongoDB dates shown in UTC`)}
      <div class="panel-body stack">
        <nav class="filters" aria-label="Baseline examples">${cases.map(([id, label]) =>
          `<a href="#model/${id}" class="filter"${id === enrollment._id ? ' aria-current="true"' : ""}>${label}</a>`).join("")}</nav>
        <div class="mapping" aria-label="Document relationships">
          <div class="mapping-node"><strong>students</strong><small>_id ${enrollment.studentId}</small>
            <small>Referenced by <code>studentId</code></small></div>
          <div class="mapping-node primary"><strong>enrollments</strong><small>_id ${enrollment._id}</small>
            <div class="mapped-child">Embedded grades[] · ${enrollment.grades.length} in baseline</div></div>
          <div class="mapping-node"><strong>courses</strong><small>_id ${enrollment.courseId}</small>
            <small>Referenced by <code>courseId</code></small></div>
        </div>
        <p class="muted">Student and course details are shared across enrollments, so each is stored once.
          Grades are embedded because they belong to, and are read with, a specific enrollment.</p>
        <div class="field-maps">
          ${disclosure("Original SQLite rows", codeBlock({
            Enrollments: model.source.Enrollments, Grades: model.source.Grades,
            Students: model.source.Students, Courses: model.source.Courses,
          }), true)}
          ${disclosure("MongoDB documents", codeBlock({
            enrollments: model.documents.enrollments, students: model.documents.students,
            courses: model.documents.courses,
          }), true)}
        </div>
        ${JSON.stringify(enrollment.grades) !== JSON.stringify(model.currentGrades)
          ? disclosure("Current demo grades", codeBlock(model.currentGrades), true) : ""}
        ${model.relatedEnrollments.length > 1 ? `<p class="muted">Same student and course, different enrollments:
          ${model.relatedEnrollments.map(row => `<a class="inline-link" href="#model/${row.id}">#${row.id} (${row.date})</a>`).join(" · ")}</p>` : ""}
      </div>
    </section>
    <section class="panel">
      ${header("Field mapping", "Track IDs, dates, contact fields, credits and individual grades through the conversion.")}
      <div class="panel-body field-maps">${model.fieldMap.map(map => disclosure(
        `${map.source} → ${map.target}`,
        `<dl class="field-pairs">${map.fields.map(([from, to]) => `<dt>${esc(from)}</dt><dd>${esc(to)}</dd>`).join("")}</dl>`,
      )).join("")}</div>
    </section>
    <section class="panel">
      ${header("Index experiment", "Documents examined on a separate benchmark collection.")}
      <div class="panel-body">
        <p>Same course filter, same ${benchmark.before.returned} matches, ${benchmark.documents.toLocaleString()} input documents.</p>
        ${benchRow("Before index", benchmark.before)}${benchRow("With index", benchmark.after)}
        <p class="muted" style="margin-top:12px">Filter <code>${esc(JSON.stringify(benchmark.filter))}</code> ·
          Index <code>${esc(benchmark.index)}</code> on courseId and studentId</p>
      </div>
    </section>
    <section class="panel">
      ${header("Run a verified query", "Open the baseline roster or grade query and compare the records against the relational source.")}
      <div class="panel-body controls">
        ${evidenceButton("course_roster", enrollment.courseId, "", "all", "baseline", "Inspect baseline roster")}
        ${evidenceButton("student_grades", enrollment.studentId, enrollment.courseId, "all", "baseline", "Inspect baseline grades")}
      </div>
    </section>
  </div>`;
}

function assistantResult(state, question, selected) {
  if (!state) return "";
  const engine = ENGINES[state.engine] || state.engine;
  if (state.state === "unsupported") {
    return `<section class="note-card"><h3>Try a supported question</h3><p>${esc(state.message)}</p></section>`;
  }
  if (state.state === "clarify") {
    return `<section class="panel">${header("Confirm the record", state.label)}
      <div class="panel-body">
        <form class="search-form" id="ask-clarify">
          <input type="hidden" name="question" value="${esc(question)}">
          ${["student", "course"].map(entity => {
            const choice = state.choices.find(entry => entry.entity === entity);
            if (!choice) {
              const value = state[entity]?.id || selected[entity];
              return value ? `<input type="hidden" name="${entity}" value="${value}">` : "";
            }
            return `<label class="field">${choice.ambiguous ? "Choose the matching" : "Choose a"} ${entity}
              <select name="${entity}" required><option value="">Select ${entity}</option>
              ${choice.options.map(row => `<option value="${row.id}">${esc(row.name)} · #${row.id}</option>`).join("")}</select></label>`;
          }).join("")}
          <button class="button button-primary" type="submit">Run query</button>
        </form>
      </div></section>`;
  }

  const studentQuery = Boolean(state.student);
  const status = state.kind === "pending_grades" ? "pending" : "all";
  const evidence = evidenceButton(state.kind, (state.student || state.course).id,
    state.student && state.course ? state.course.id : "", status);
  const target = state.kind === "student_grades" ? `#student/${state.student.id}?course=${state.course.id}`
    : studentQuery ? `#student/${state.student.id}` : `#course/${state.course.id}?status=${status}`;
  return `<section class="panel">
    ${header(state.label, [engine, state.student && `${state.student.name} · #${state.student.id}`,
      state.course && `${state.course.name} · #${state.course.id}`].filter(Boolean).join(" / "),
      `<div class="controls">${evidence}<a class="button button-secondary" href="${target}">Open in workspace</a></div>`)}
    ${table([studentQuery ? "Course" : "Student", "Enrollment", "Date", "Grades"], state.rows.map(row => `<tr>
      <th scope="row">${esc(studentQuery ? row.courseName : row.studentName)}</th><td>${enrollmentButton(row.enrollmentId)}</td>
      <td>${row.date}</td><td>${row.grades?.length ? row.grades.map(grade => `<span class="tag">${esc(grade.grade)}</span>`).join(" ")
        : statusTag(row.gradeCount)}</td></tr>`), "No matching records", "The question ran successfully and returned no rows.")}
  </section>`;
}

export function askView({question, result, selected, busy, error}) {
  return `<div class="stack">
    ${title("Ask the data", "Ask about student enrollments, grades, or course rosters.")}
    <section class="panel">
      ${header("Question")}
      <div class="panel-body stack">
        <form class="search-form" id="ask-question">
          <label class="field">Ask about the demo records<input name="question" type="text" placeholder="Which enrollments still have no grades?"
            required maxlength="280" value="${esc(question)}"></label>
          <button class="button button-primary" type="submit"${busy ? " disabled" : ""}>${busy ? "Running…" : "Run query"}</button>
        </form>
        ${sampleButtons(PROMPTS)}
      </div>
    </section>
    ${error ? `<div class="error-box" role="alert">${esc(error)}</div>` : ""}
    ${assistantResult(result, question, selected)}
  </div>`;
}

export function enrollmentView(row) {
  return `<div class="stack">
    <dl class="record-facts">
      <div><dt>Student</dt><dd><a href="#student/${row.student.id}" data-close-dialog>${esc(row.student.name)}</a> · #${row.student.id}</dd></div>
      <div><dt>Course</dt><dd><a href="#course/${row.course.id}" data-close-dialog>${esc(row.course.name)}</a></dd></div>
      <div><dt>Enrollment date</dt><dd>${row.date}</dd></div>
    </dl>
    ${row.grades.length ? `<div><h3>Recorded grades</h3><div class="controls" style="margin-top:8px">
      ${row.grades.map(grade => `<span class="tag">${esc(grade.grade)} · Grade #${grade.gradeId}</span>`).join("")}</div></div>`
      : `<form class="search-form" id="add-grade" data-id="${row.id}">
        <label class="field"><span>Add the first grade to this demo enrollment</span>
          <input name="grade" aria-label="Letter grade" maxlength="1" pattern="[A-Za-z]" required placeholder="A–Z" autocomplete="off"></label>
        <button class="button button-primary" type="submit">Save grade</button>
      </form>`}
    <a class="inline-link" href="#model/${row.id}" data-close-dialog>Inspect this enrollment in the model lab</a>
  </div>`;
}

export function evidenceView(result) {
  return `<div class="stack">
    <div class="controls"><span class="tag neutral">${esc(result.database)}</span>
      <span class="tag">${result.rows.length} ${result.rows.length === 1 ? "row" : "rows"}</span>
      <span class="tag${result.matchesSource ? "" : " pending"}">${result.matchesSource ? "Matches relational source" : "Differs from source fixture"}</span></div>
    <div class="controls"><button class="button button-secondary" data-action="copy-query" type="button">Copy mongosh query</button>
      <span class="copy-status" role="status"></span></div>
    ${disclosure("MongoDB query", codeBlock(result.command), true)}
    ${disclosure("Actual MongoDB results", codeBlock(result.rows))}
  </div>`;
}
