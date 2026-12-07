
import {
  askView, coursesView, enrollmentView, esc, evidenceView, modelView,
  overviewView, rosterView, studentsView, studentView,
} from "./views.js";

const main = document.querySelector("#main");
const breadcrumb = document.querySelector("#breadcrumb");
const dialog = document.querySelector("#detail-dialog");
const dialogTitle = document.querySelector("#dialog-title");
const dialogContent = document.querySelector("#dialog-content");
const toast = document.querySelector(".toast");
const ask = {question: "", result: null, selected: {}, error: "", busy: false};

let routeVersion = 0;
let dialogVersion = 0;
let askVersion = 0;
let currentQuery = "";
let toastTimer;

function route() {
  const [path, rawQuery] = (location.hash.slice(1) || "overview").split("?", 2);
  const [page, value] = path.split("/", 2);
  return {page, value, search: new URLSearchParams(rawQuery)};
}

function navigate(hash) {
  if (location.hash === hash) void render();
  else location.hash = hash;
}

async function api(path, options = {}) {
  const response = await fetch(`/api/${path}`, {
    ...options,
    headers: options.body ? {"Content-Type": "application/json"} : {},
  });
  const data = response.headers.get("Content-Type")?.includes("application/json")
    ? await response.json() : {};
  if (!response.ok) {
    const message = typeof data.detail === "string" ? data.detail
      : Array.isArray(data.detail) ? data.detail.map(entry => entry.msg).join(" ") : "";
    throw new Error(message || `Request failed (${response.status}).`);
  }
  return data;
}

function showError(message) {
  return `<div class="error-box" role="alert"><strong>Unable to complete the request.</strong> ${esc(message)}</div>`;
}

function announce(message) {
  clearTimeout(toastTimer);
  toast.textContent = message;
  toast.hidden = false;
  toastTimer = setTimeout(() => { toast.hidden = true; }, 3500);
}

function evidencePath(kind, id, course, status, dataset) {
  const parameters = new URLSearchParams({identifier: id, status, dataset});
  if (course) parameters.set("course_id", course);
  return `evidence/${kind}?${parameters}`;
}

async function render({focus = false} = {}) {
  const version = ++routeVersion;
  const {page, value, search} = route();
  const section = {student: "students", course: "courses"}[page] || page;
  const labels = {overview: "Overview", students: "Students", courses: "Courses", model: "Model lab", ask: "Ask the data"};
  breadcrumb.textContent = labels[section] || "Overview";
  for (const link of document.querySelectorAll("[data-route]")) {
    if (link.dataset.route === section) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  main.setAttribute("aria-busy", "true");
  let content;
  try {
    switch (page) {
      case "students": {
        const term = (search.get("q") || "").slice(0, 100);
        content = studentsView(await api(`students?${new URLSearchParams({q: term})}`), term);
        break;
      }
      case "student": {
        const id = encodeURIComponent(value || "");
        const selected = Number(search.get("course")) || null;
        const [student, grades] = await Promise.all([
          api(`students/${id}/courses`),
          selected ? api(`students/${id}/grades?course_id=${selected}`) : Promise.resolve(null),
        ]);
        content = studentView(student, selected, grades);
        break;
      }
      case "courses":
        content = coursesView(await api("overview"));
        break;
      case "course": {
        const status = search.get("status") || "all";
        content = rosterView(await api(`courses/${encodeURIComponent(value || "")}/roster?${new URLSearchParams({status})}`));
        break;
      }
      case "model":
        content = modelView(await api(`model?enrollment_id=${encodeURIComponent(value || "1004")}`));
        break;
      case "ask":
        content = askView(ask);
        break;
      default:
        content = overviewView(await api("overview"));
    }
  } catch (error) {
    content = showError(error.message);
  }
  if (version === routeVersion) {
    main.innerHTML = content;
    for (const table of main.querySelectorAll("table")) {
      const labels = Array.from(table.tHead.rows[0].cells, cell => cell.textContent);
      for (const row of table.tBodies[0].rows) {
        Array.from(row.cells).forEach((cell, index) => { cell.dataset.label = labels[index]; });
      }
    }
    main.setAttribute("aria-busy", "false");
    if (focus) main.focus({preventScroll: true});
  }
}

function showDialog(title) {
  const version = ++dialogVersion;
  dialogTitle.textContent = title;
  dialogContent.innerHTML = '<div class="loading" role="status">Loading…</div>';
  if (!dialog.open) dialog.showModal();
  return version;
}

async function openEnrollment(id) {
  const version = showDialog(`Enrollment #${id}`);
  try {
    const row = await api(`enrollments/${encodeURIComponent(id)}`);
    if (version === dialogVersion && dialog.open) dialogContent.innerHTML = enrollmentView(row);
  } catch (error) {
    if (version === dialogVersion && dialog.open) dialogContent.innerHTML = showError(error.message);
  }
}

async function openEvidence({kind, id, course, status, dataset}) {
  const version = showDialog("Query evidence");
  try {
    const result = await api(evidencePath(kind, id, course, status, dataset));
    if (version === dialogVersion && dialog.open) {
      currentQuery = result.command;
      dialogTitle.textContent = result.label;
      dialogContent.innerHTML = evidenceView(result);
    }
  } catch (error) {
    if (version === dialogVersion && dialog.open) dialogContent.innerHTML = showError(error.message);
  }
}

async function runAssistant(question, selected = {}) {
  const version = ++askVersion;
  Object.assign(ask, {question: question.trim(), result: null, selected, error: "", busy: true});
  if (route().page === "ask") void render();
  const payload = {question: ask.question};
  for (const field of ["student", "course"]) {
    if (selected[field]) payload[`${field}_id`] = selected[field];
  }
  try {
    const result = await api("ask", {method: "POST", body: JSON.stringify(payload)});
    if (version === askVersion) ask.result = result;
  } catch (error) {
    if (version === askVersion) ask.error = error.message;
  } finally {
    if (version === askVersion) {
      ask.busy = false;
      if (route().page === "ask") void render();
    }
  }
}

async function refreshAssistantRows() {
  const answer = ask.result;
  if (answer?.state !== "ok") return;
  const {kind, student, course} = answer;
  const id = (student || course).id;
  const related = student && course ? course.id : "";
  const status = kind === "pending_grades" ? "pending" : "all";
  try {
    const updated = await api(evidencePath(kind, id, related, status, "demo"));
    if (ask.result === answer) ask.result = {...answer, rows: updated.rows};
  } catch {
    if (ask.result === answer) ask.result = null;
  }
}

async function saveGrade(form, grade) {
  const version = dialogVersion;
  const submit = form.querySelector('button[type="submit"]');
  submit.disabled = true;
  form.parentElement.querySelector("[role=alert]")?.remove();
  try {
    const updated = await api(`enrollments/${form.dataset.id}/grade`, {
      method: "POST", body: JSON.stringify({grade: grade.toUpperCase()}),
    });
    if (version === dialogVersion && dialog.open) {
      dialogContent.innerHTML = enrollmentView(updated.enrollment);
    }
    await refreshAssistantRows();
    await render();
    announce(`Grade ${updated.entry.grade} saved for enrollment #${updated.enrollment.id}.`);
  } catch (error) {
    if (version === dialogVersion && form.isConnected) {
      form.insertAdjacentHTML("beforebegin", showError(error.message));
      submit.disabled = false;
      if (error.message.startsWith("This enrollment already has a grade")) {
        form.parentElement.querySelector("[role=alert]").insertAdjacentHTML("beforeend",
          ` <button type="button" class="text-button" data-action="enrollment" data-id="${form.dataset.id}">Refresh record</button>`);
        await refreshAssistantRows();
        await render();
      }
    }
  }
}

document.addEventListener("submit", event => {
  const form = event.target;
  const formId = form.id;
  if (!["student-search", "student-grades", "ask-question", "ask-clarify", "add-grade"].includes(formId)) return;
  event.preventDefault();
  const values = new FormData(form);
  if (formId === "student-search") {
    const term = values.get("q").trim();
    navigate(term ? `#students?${new URLSearchParams({q: term})}` : "#students");
  } else if (formId === "student-grades") {
    navigate(`#student/${form.dataset.id}?${new URLSearchParams({course: values.get("course")})}`);
  } else if (formId === "ask-question" || formId === "ask-clarify") {
    const selected = {student: Number(values.get("student")), course: Number(values.get("course"))};
    void runAssistant(values.get("question"), selected);
  } else if (formId === "add-grade") {
    void saveGrade(form, values.get("grade"));
  }
});

document.addEventListener("click", async event => {
  if (event.target.closest(".skip-link")) {
    event.preventDefault();
    main.focus();
    return;
  }
  if (event.target.closest("[data-close-dialog]")) dialog.close();
  const trigger = event.target.closest("[data-action]");
  if (!trigger) return;
  const {action, id, question} = trigger.dataset;
  if (action === "enrollment") {
    void openEnrollment(id);
  } else if (action === "evidence") {
    void openEvidence(trigger.dataset);
  } else if (action === "sample") {
    if (route().page !== "ask") navigate("#ask");
    void runAssistant(question);
  } else if (action === "copy-query") {
    const status = trigger.parentElement.querySelector(".copy-status");
    try {
      await navigator.clipboard.writeText(currentQuery);
      status.textContent = "Query copied.";
    } catch {
      status.textContent = "Select and copy the query text below.";
    }
  }
});

window.addEventListener("hashchange", () => {
  if (dialog.open) dialog.close();
  void render({focus: true});
  window.scrollTo(0, 0);
});
void render();
