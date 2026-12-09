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

function detailList(title, values, heading) {
  const section = document.createElement("section");
  section.append(element(heading, title));
  const list = document.createElement("ul");
  for (const value of values) list.append(element("li", value));
  section.append(list);
  return section;
}

function verificationDetails(item, heading) {
  const details = [detailList("Acceptance checks", item.acceptance, heading)];
  if (item.evidence.length) details.push(detailList("Verification evidence", item.evidence, heading));
  return details;
}

function statusBadge(item) {
  const badge = element("span", statusLabels[item.status], "badge");
  badge.dataset.status = item.status;
  return badge;
}

function workItem(item) {
  const task = element("details", "", "task");
  task.id = item.id;
  const header = document.createElement("summary");
  header.append(element("span", item.id, "task-id"), element("span", item.title, "task-title"), statusBadge(item));
  const stageLink = element("a", "Open stage page", "stage-link");
  stageLink.href = `stages/${item.id.toLowerCase()}/index.html`;
  stageLink.setAttribute("aria-label", `Open ${item.id} stage page`);
  const body = element("div", "", "task-body");
  body.append(
    element("p", item.summary),
    element("p", "Work area · " + item.area, "muted"),
    element("p", "Depends on · " + (item.depends_on.join(", ") || "None"), "muted"),
    stageLink,
    ...verificationDetails(item, "h3"),
  );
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

function showStage(item) {
  const header = element("header", "", "stage-heading");
  const status = element("p", "", "stage-status");
  status.append(element("span", item.id, "task-id"), statusBadge(item));
  header.append(
    status,
    element("h1", item.title),
    element("p", item.summary, "goal"),
    element("p", "Work area · " + item.area, "muted"),
    element("p", "Depends on · " + (item.depends_on.join(", ") || "None"), "muted"),
  );
  const content = document.getElementById("stage");
  content.prepend(header);
  content.append(...verificationDetails(item, "h2"));
  document.getElementById("notice").hidden = true;
  content.hidden = false;
}

function loadRoadmap(scriptUrl) {
  if (location.protocol === "file:") {
    return new Promise((resolve, reject) => {
      const dataScript = document.createElement("script");
      dataScript.src = new URL("roadmap-data.js", scriptUrl);
      dataScript.onload = () => resolve(globalThis.autocarpRoadmap);
      dataScript.onerror = reject;
      document.head.append(dataScript);
    });
  }
  return fetch(new URL("roadmap.json", scriptUrl), { cache: "no-store" }).then(response => {
    if (!response.ok) throw new Error("Could not load the roadmap.");
    return response.json();
  });
}

const stagePage = document.querySelector("main[data-stage]");
loadRoadmap(document.currentScript.src)
  .then(roadmap => {
    if (!stagePage) {
      showRoadmap(roadmap);
      return;
    }
    const item = roadmap.items.find(item => item.id === stagePage.dataset.stage);
    if (!item) throw new Error("Work item was not found.");
    showStage(item);
  })
  .catch(() => {
    document.getElementById("notice").textContent =
      "Could not load the roadmap. Open the page from the complete control_center folder.";
  });
