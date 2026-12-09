"use strict";

const statusLabels = {
  ready: "Ready",
  in_progress: "In progress",
  blocked: "Blocked",
  planned: "Planned",
  verified: "Verified",
};

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (content) node.textContent = content;
  if (className) node.className = className;
  return node;
}

function detailList(title, values) {
  const section = document.createElement("section");
  section.append(element("h3", title));
  const list = document.createElement("ul");
  for (const value of values) list.append(element("li", value));
  section.append(list);
  return section;
}

function workItem(item) {
  const task = element("details", "", "task");
  task.id = item.id;
  const header = document.createElement("summary");
  const badge = element("span", statusLabels[item.status], "badge");
  badge.dataset.status = item.status;
  header.append(element("span", item.id, "task-id"), element("span", item.title, "task-title"), badge);
  const body = element("div", "", "task-body");
  body.append(
    element("p", item.summary),
    element("p", "Work area · " + item.area, "muted"),
    element("p", "Depends on · " + (item.depends_on.join(", ") || "None"), "muted"),
    detailList("Acceptance checks", item.acceptance),
  );
  if (item.evidence.length) body.append(detailList("Verification evidence", item.evidence));
  task.append(header, body);
  return task;
}

function showRoadmap(roadmap) {
  const { items, milestone, goal } = roadmap;
  const byId = new Map(items.map(item => [item.id, item]));
  const verified = items.filter(item => item.status === "verified").length;
  const next = items.find(item => item.status === "ready" &&
    item.depends_on.every(id => byId.get(id)?.status === "verified"));
  document.getElementById("milestone").textContent = milestone;
  document.getElementById("goal").textContent = goal;
  document.getElementById("progress-count").textContent = verified + " of " + items.length + " items verified";
  const progress = document.getElementById("progress");
  progress.max = items.length;
  progress.value = verified;

  const list = document.getElementById("work-list");
  const filter = document.getElementById("status-filter");

  function renderList() {
    const visible = items.filter(item => filter.value === "all" || item.status === filter.value);
    document.getElementById("filter-count").textContent = visible.length + " of " + items.length + " shown";
    list.replaceChildren(...visible.map(workItem));
    if (!visible.length) list.append(element("p", "No work items with this status.", "empty"));
  }

  filter.addEventListener("change", renderList);
  renderList();

  if (next) {
    document.getElementById("next-summary").textContent = next.summary;
    const link = document.getElementById("next-link");
    link.textContent = next.id + " · " + next.title;
    link.href = "#" + next.id;
    link.addEventListener("click", event => {
      event.preventDefault();
      if (filter.value !== "all" && filter.value !== next.status) {
        filter.value = "all";
        renderList();
      }
      const task = document.getElementById(next.id);
      task.open = true;
      task.querySelector("summary").focus();
      task.scrollIntoView({ block: "nearest" });
    });
    document.getElementById("next").hidden = false;
  }

  document.getElementById("notice").hidden = true;
  document.getElementById("dashboard").hidden = false;
}

fetch("roadmap.json", { cache: "no-store" })
  .then(response => {
    if (!response.ok) throw new Error("Could not load the roadmap.");
    return response.json();
  })
  .then(showRoadmap)
  .catch(() => {
    document.getElementById("notice").textContent =
      "Could not load the roadmap. Start the local server with uv run --locked carpagent dashboard.";
  });
