"use strict";

const $ = id => document.getElementById(id);
const state = { user: null, data: { tasks: [], projects: [], departments: [] }, dept: "", page: "overview" };
const labels = { pending: "Pending approval", approved: "Approved", rejected: "Rejected", in_progress: "In progress", completed: "Completed", normal: "Normal", low: "Low", high: "High", urgent: "Urgent" };
const apiRoot = new URL("./api/", window.location.href);

function node(tag, className, value) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (value !== undefined) element.textContent = String(value);
  return element;
}
function notice(id, message, error = false) {
  const el = $(id);
  el.textContent = message;
  el.classList.toggle("error", error);
}
async function request(path, data) {
  const headers = { "Accept": "application/json" };
  const options = { credentials: "same-origin", headers, cache: "no-store" };
  if (data !== undefined) {
    options.method = "POST";
    options.body = JSON.stringify(data);
    headers["Content-Type"] = "application/json";
    headers["X-PM-Client"] = "dashboard";
    if (state.user) headers["X-CSRF-Token"] = state.user.csrf;
  }
  let response;
  try {
    response = await fetch(new URL(path, apiRoot), options);
  } catch {
    throw new Error("Cannot connect to the Control Center server. Check your connection.");
  }
  if (!response.headers.get("content-type")?.includes("application/json") || response.status === 404 && path === "me") {
    throw new Error("The Control Center server is unavailable. This application requires the Python backend; static GitHub Pages cannot host the database or login.");
  }
  const result = await response.json();
  if (!response.ok) {
    const err = new Error(typeof result.detail === "string" ? result.detail : "Please check your input and try again.");
    err.status = response.status;
    if (err.status === 401 && state.user) showLogin("Session expired. Please sign in again.");
    throw err;
  }
  return result;
}
function showLogin(message = "") {
  state.user = null;
  state.data = { tasks: [], projects: [], departments: [] };
  state.dept = "";
  state.page = "overview";
  // Clear all rendered information when signing out or losing a session.
  for (const id of ["task-list", "project-list", "audit-list", "metrics", "department-nav", "task-project", "task-dept", "filter-project"]) $(id).replaceChildren();
  $("task-form").reset();
  $("project-form").reset();
  $("task-search").value = "";
  $("filter-status").value = "";
  $("account-name").textContent = "";
  $("account-role").textContent = "";
  $("password").value = "";
  $("workspace").hidden = true;
  $("login-view").hidden = false;
  notice("login-message", message, Boolean(message));
}
function updateConnection(connected) {
  $("connection-text").textContent = connected ? "Connected" : "Disconnected";
  document.querySelector(".connection-dot").classList.toggle("offline", !connected);
}
function options(select, choices, placeholder) {
  const selected = select.value;
  select.replaceChildren();
  if (placeholder) {
    const opt = node("option", "", placeholder);
    opt.value = "";
    select.append(opt);
  }
  for (const [value, name] of choices) {
    const option = node("option", "", name);
    option.value = value;
    select.append(option);
  }
  if ([...select.options].some(o => o.value === selected)) select.value = selected;
}
function departmentName(id) {
  return state.data.departments.find(d => d.id === id)?.name || id;
}
function navButton(name, id) {
  const button = node("button", "nav-item", name);
  button.type = "button";
  button.dataset.department = id;
  button.addEventListener("click", () => navigate("overview", id));
  return button;
}
function renderNav() {
  const nav = $("department-nav");
  nav.replaceChildren(...state.data.departments.map(d => navButton(d.name, d.id)));
  for (const id of ["overview", "projects", "audit"]) $("nav-" + id).classList.toggle("active", state.page === id && !state.dept);
  for (const button of nav.children) button.classList.toggle("active", button.dataset.department === state.dept);
}
function navigate(page, dept = "") {
  if (!state.user || (page === "audit" && state.user.role !== "admin")) return;
  state.page = page;
  state.dept = dept;
  for (const id of ["overview", "projects", "audit"]) $(id + "-page").hidden = id !== page;
  renderNav();
  if (page === "overview") renderTasks();
  if (page === "projects") renderProjects();
  if (page === "audit") refreshAudit();
}
function emptyRow(body, colspan, message) {
  const tr = node("tr");
  const td = node("td", "empty", message);
  td.colSpan = colspan;
  tr.append(td); body.append(tr);
}
function badge(status) {
  const permitted = Object.hasOwn(labels, status) ? status : "";
  return node("span", "badge " + permitted, labels[status] || status);
}
function button(label, cls, handler) {
  const el = node("button", cls, label);
  el.type = "button";
  el.addEventListener("click", handler);
  return el;
}
function countMetrics(tasks) {
  const metrics = [
    ["Total tasks", tasks.length, ""],
    ["Pending approval", tasks.filter(t => t.status === "pending").length, "warn"],
    ["Active", tasks.filter(t => ["approved", "in_progress"].includes(t.status)).length, ""],
    ["Completed", tasks.filter(t => t.status === "completed").length, "good"]
  ];
  $("metrics").replaceChildren(...metrics.map(([label, count, cls]) => {
    const metric = node("div", "metric " + cls);
    metric.append(node("span", "", label), node("strong", "", count));
    return metric;
  }));
}
function renderTasks() {
  if (!state.user) return;
  const isAdmin = state.user.role === "admin";
  const deptTasks = state.data.tasks.filter(t => !state.dept || t.department === state.dept);
  $("overview-heading").textContent = state.dept ? departmentName(state.dept) : "Project overview";
  $("overview-subtitle").textContent = isAdmin ? "Monitor tasks and departmental approvals." : "Work on tasks assigned to your department after approval.";
  $("tasks-heading").textContent = state.dept ? departmentName(state.dept) + " tasks" : "All tasks";
  countMetrics(deptTasks);
  const query = $("task-search").value.trim().toLowerCase();
  const project = $("filter-project").value;
  const status = $("filter-status").value;
  const rows = deptTasks.filter(t => (!status || t.status === status) &&
    (!project || String(t.project_id) === project) &&
    (!query || [t.title, t.project, t.company].some(s => s.toLowerCase().includes(query))));
  $("task-count").textContent = rows.length + " of " + deptTasks.length + " tasks";
  const body = $("task-list");
  body.replaceChildren();
  if (!rows.length) {
    emptyRow(body, 6, "No matching tasks.");
    return;
  }
  for (const task of rows) {
    const tr = node("tr");
    const title = node("td", "task-description");
    title.append(node("strong", "", task.title), node("span", "task-meta", task.project + " · " + task.company));
    const priority = node("td");
    priority.append(badge(task.priority));
    const statusCell = node("td");
    statusCell.append(badge(task.status));
    const actions = node("td");
    const group = node("div", "actions");
    if (task.status === "pending" && isAdmin) {
      group.append(button("Approve", "approve", () => updateTask(task.id, "approved", group)),
        button("Reject", "reject", () => updateTask(task.id, "rejected", group)));
    } else if (task.status === "approved") {
      group.append(button("Start", "", () => updateTask(task.id, "in_progress", group)));
    } else if (task.status === "in_progress") {
      group.append(button("Complete", "approve", () => updateTask(task.id, "completed", group)));
    } else {
      group.append(node("span", "muted", task.status === "pending" ? "Awaiting approval" : "—"));
    }
    actions.append(group);
    tr.append(title, node("td", "", departmentName(task.department)), priority,
      node("td", "", task.due_date || "—"), statusCell, actions);
    body.append(tr);
  }
}
function renderProjects() {
  const body = $("project-list");
  body.replaceChildren();
  if (!state.data.projects.length) return emptyRow(body, 4, "No projects are available.");
  for (const project of state.data.projects) {
    const tasks = state.data.tasks.filter(t => t.project_id === project.id);
    const tr = node("tr");
    tr.append(node("td", "", project.title), node("td", "", project.company),
      node("td", "", tasks.length), node("td", "", tasks.filter(t => t.status === "completed").length));
    body.append(tr);
  }
}
async function refreshData() {
  const current = state.user;
  if (!current) return;
  try {
    const data = await request("dashboard");
    if (state.user !== current) return;
    state.data = data;
    const projectChoices = data.projects.map(p => [String(p.id), p.title + " · " + p.company]);
    options($("task-project"), projectChoices, "Select a project");
    options($("task-dept"), data.departments.map(d => [d.id, d.name]), "Select department");
    options($("filter-project"), projectChoices, "All projects");
    $("assign-button").disabled = !data.projects.length;
    $("no-project-hint").hidden = Boolean(data.projects.length);
    updateConnection(true);
    renderNav(); renderTasks(); renderProjects();
  } catch (error) {
    if (state.user) { updateConnection(false); notice("message", error.message, true); }
    throw error;
  }
}
async function refreshAudit() {
  try {
    const current = state.user;
    const data = await request("audit");
    if (!current || state.user !== current || current.role !== "admin") return;
    const body = $("audit-list");
    body.replaceChildren();
    if (!data.events.length) return emptyRow(body, 5, "No recorded events yet.");
    for (const e of data.events) {
      const row = node("tr");
      row.append(node("td", "", new Date(e.created_at).toLocaleString()),
        node("td", "", e.actor), node("td", "", e.action.replaceAll("_", " ")),
        node("td", "", e.entity_type + " #" + e.entity_id), node("td", "", e.detail));
      body.append(row);
    }
  } catch (error) {
    if (state.user) notice("message", error.message, true);
  }
}
async function showWorkspace(user) {
  state.user = user;
  $("account-name").textContent = user.username;
  $("account-role").textContent = user.role === "admin" ? "Administrator" : "Department member";
  document.querySelectorAll(".admin-only").forEach(el => { el.hidden = user.role !== "admin"; });
  $("login-view").hidden = true;
  $("workspace").hidden = false;
  notice("message", "");
  navigate("overview");
  await refreshData();
  if (user.role !== "admin" && state.user === user) {
    $("account-role").textContent = departmentName(user.department) + " member";
  }
}
async function updateTask(id, status, group) {
  if (status === "rejected" && !window.confirm("Reject this task? Rejected tasks cannot be executed.")) return;
  for (const b of group.querySelectorAll("button")) b.disabled = true;
  try {
    await request("tasks/" + id + "/status", {status});
    notice("message", "Task updated: " + labels[status] + ".");
    await refreshData();
  } catch (error) {
    if (state.user) notice("message", error.message, true);
  } finally {
    for (const b of group.querySelectorAll("button")) b.disabled = false;
  }
}
$("login-form").addEventListener("submit", async event => {
  event.preventDefault();
  $("login-button").disabled = true;
  notice("login-message", "Signing in…");
  try {
    const result = await request("login", {username: $("username").value, password: $("password").value});
    $("password").value = "";
    await showWorkspace(result.user);
  } catch (e) {
    if (!state.user) notice("login-message", e.message, true);
  } finally {
    $("login-button").disabled = false;
  }
});
$("logout").addEventListener("click", async () => {
  try { await request("logout", {}); showLogin(); notice("login-message", "Signed out."); }
  catch (error) { if (state.user) notice("message", error.message, true); }
});
$("project-form").addEventListener("submit", async event => {
  event.preventDefault();
  const submit = event.submitter;
  submit.disabled = true;
  try {
    await request("projects", {title: $("project-title").value, company: $("project-company").value});
    $("project-form").reset();
    notice("message", "Project created.");
    await refreshData();
  } catch (e) { if (state.user) notice("message", e.message, true); }
  finally { submit.disabled = false; }
});
$("task-form").addEventListener("submit", async event => {
  event.preventDefault();
  const submit = event.submitter;
  submit.disabled = true;
  try {
    await request("tasks", {project_id: Number($("task-project").value), department: $("task-dept").value,
      title: $("task-title").value, priority: $("task-priority").value, due_date: $("task-due").value || null});
    $("task-title").value = ""; $("task-due").value = "";
    notice("message", "Task assigned. Awaiting administrator approval.");
    await refreshData();
  } catch (e) { if (state.user) notice("message", e.message, true); }
  finally { submit.disabled = !state.data.projects.length; }
});
for (const id of ["overview", "projects", "audit"]) $("nav-" + id).addEventListener("click", () => navigate(id));
for (const id of ["task-search", "filter-project", "filter-status"]) $(id).addEventListener(id === "task-search" ? "input" : "change", renderTasks);
$("refresh").addEventListener("click", async () => { try { await refreshData(); notice("message", "Dashboard refreshed."); } catch {} });
$("refresh-audit").addEventListener("click", refreshAudit);
(async () => {
  try { const result = await request("me"); await showWorkspace(result.user); }
  catch (error) { if (!state.user && error.status !== 401) notice("login-message", error.message, true); }
})();
