"use strict";

const $ = (id) => document.getElementById(id);
const STATUSES = {
  AUTO_QUALIFIED: "Auto-qualified",
  NEEDS_REVIEW: "Needs review",
  APPROVED: "Approved",
  REJECTED: "Rejected",
};
const FILTERS = [
  ["", "All leads"], ["NEEDS_REVIEW", STATUSES.NEEDS_REVIEW],
  ["AUTO_QUALIFIED", STATUSES.AUTO_QUALIFIED], ["APPROVED", STATUSES.APPROVED],
  ["REJECTED", STATUSES.REJECTED],
];
const SOURCES = { email: "Email", form: "Web form", dm: "Direct message", transcript: "Transcript" };
const FIELDS = {
  contact_name: "Contact name", email: "Email", company_name: "Company",
  company_domain: "Company domain", intent: "Intent", urgency: "Urgency",
  budget: "Budget", summary: "Summary",
};
const CHOICES = {
  intent: ["SALES", "PARTNERSHIP", "SUPPORT", "SPAM", "UNKNOWN"],
  urgency: ["HIGH", "MEDIUM", "LOW"],
};
const ICONS = {
  layers: '<path d="m12 3 9 5-9 5-9-5 9-5ZM3 12l9 5 9-5M3 16l9 5 9-5"/>',
  inbox: '<path d="M4 5h16l2 9v5H2v-5l2-9Z"/><path d="M2 14h6l2 2h4l2-2h6"/>',
  upload: '<path d="M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5"/>',
  settings: '<path d="M4 7h16M4 12h16M4 17h16M8 5v4m8 1v4m-7 1v4"/>',
  code: '<path d="m8 6-6 6 6 6m8-12 6 6-6 6m-3-15-2 18"/>',
  external: '<path d="M13 5h6v6m0-6-9 9m8 0v5H5V6h5"/>',
  chevron: '<path d="m9 6 6 6-6 6"/>',
  refresh: '<path d="M20 11a8 8 0 1 0-1.8 6M20 4v7h-7"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  bolt: '<path d="m13 2-9 12h7l-1 8 10-12h-7l1-8Z"/>',
  "check-circle": '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  download: '<path d="M12 3v13m-5-5 5 5 5-5M4 16v4h16v-4"/>',
  search: '<circle cx="10.5" cy="10.5" r="6"/><path d="m15 15 5 5"/>',
  x: '<path d="m6 6 12 12M18 6 6 18"/>',
};
const PRESETS = [
  ["Qualified sales", "email", "fwd: hi!! got your contact from a friend. we run a 40-person logistics startup called FreightPulse (freightpulse.com) and our ops team is drowning in manual whatsapp orders. can we hop on a call this week? need to fix this before Q1. - Neha, neha@freightpulse.com"],
  ["Needs review", "dm", "hey do u guys build custom ai agents? we might need one for our clinic soon, let me know pricing. reach me at doc.rahul99@gmail.com"],
  ["Spam", "form", "BUY CHEAP FOLLOWERS NOW CLICK HERE!!!"],
];

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });
const timeFormat = new Intl.DateTimeFormat(undefined, { timeStyle: "short" });
const detail = $("detail");
const LIST_LIMIT = 1000;
let detailOpener;
let leads = null;
let statusPage;
let listError = "";
let filter = "";
let listRequest = 0;
let detailRequest = 0;
let toastTimer;
let activeBatch = false;
let exporting = false;
let settingsRequest = 0;

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function drawIcon(node, name) {
  node.dataset.icon = name;
  node.setAttribute("aria-hidden", "true");
  // Only the static icon registry is parsed as markup. Lead data is inserted as text.
  node.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + ICONS[name] + "</svg>";
  return node;
}

function icon(name, className = "") {
  return drawIcon(el("span", { className }), name);
}

function button(label, className = "secondary", onClick, glyph) {
  return el("button", { type: "button", className: "button " + className, onclick: onClick },
    ...(glyph ? [icon(glyph), label] : [label]));
}

function labelFor(value) {
  if (!value) return "—";
  return STATUSES[value] || value.toLowerCase().replace(/_/g, " ").replace(/^./, (char) => char.toUpperCase());
}

function badge(value) {
  return el("span", { className: "badge " + value, textContent: labelFor(value) });
}

function showText(node, text = "") {
  node.hidden = !text;
  node.textContent = text;
}

function notify(text) {
  clearTimeout(toastTimer);
  showText($("message"), text);
  toastTimer = setTimeout(() => showText($("message")), 6000);
}

async function api(path, { json, ...options } = {}) {
  if (json !== undefined) {
    options.body = JSON.stringify(json);
    options.headers = { "Content-Type": "application/json" };
  }
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("Could not reach the server. Check your connection and try again.");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok || data === null) {
    const error = new Error(data?.error || `Request failed (HTTP ${response.status}).`);
    error.status = response.status;
    throw error;
  }
  return data;
}

function pending(button, label) {
  const children = [...button.childNodes];
  button.disabled = true;
  button.textContent = label;
  return () => {
    button.replaceChildren(...children);
    button.disabled = false;
  };
}

function openDialog(id) {
  const dialog = $(id);
  if (dialog.open) return;
  dialog.showModal();
  if (id === "settings-dialog") loadSettings();
}

function setFilter(value) {
  filter = value;
  for (const control of document.querySelectorAll("[data-status]")) {
    const active = control.dataset.status === filter;
    control.classList.toggle("active", active);
    control.setAttribute("aria-pressed", String(active));
  }
  $("export").title = "Export " + (filter ? STATUSES[filter].toLowerCase() + " leads" : "all leads") + " by status. Search text is excluded.";
  renderLeads();
  if (filter && leads?.length >= LIST_LIMIT) loadLeads();
}

async function loadLeads() {
  const request = ++listRequest;
  const wanted = filter;
  try {
    const result = await api("/api/leads");
    if (request !== listRequest) return;
    leads = result;
    if (result.length >= LIST_LIMIT && wanted && wanted === filter) {
      const rows = await api(`/api/leads?status=${encodeURIComponent(wanted)}`);
      if (request !== listRequest) return;
      statusPage = { filter: wanted, rows };
    } else {
      statusPage = null;
    }
    listError = "";
    renderLeads();
  } catch (error) {
    if (request !== listRequest) return;
    listError = error.message;
    renderLeads();
  }
}

function formatDate(value) {
  const date = new Date(value);
  if (!value || Number.isNaN(date.getTime())) return ["—", ""];
  return [dateFormat.format(date), timeFormat.format(date)];
}

function leadRow(lead) {
  const x = lead.extracted;
  const name = x.contact_name || x.email || "Unknown contact";
  const initials = name === "Unknown contact" ? "?" : name.split(/[\s@._-]+/).slice(0, 2)
    .map((word) => Array.from(word)[0] || "").join("").toUpperCase();
  const open = el("button", { type: "button", className: "contact-link", textContent: name });
  open.dataset.leadId = lead.lead_id;
  open.onclick = (event) => {
    event.stopPropagation();
    showLead(lead.lead_id, open);
  };
  const contact = el("div", { className: "contact" }, el("span", { className: "avatar", textContent: initials }),
    el("div", {}, open, el("span", { className: "contact-meta", textContent:
      (x.contact_name && x.email) || SOURCES[lead.source] || labelFor(lead.source) }),
    el("span", { className: "contact-meta mobile-company", textContent: x.company_name || x.company_domain || "" })));
  contact.firstChild.setAttribute("aria-hidden", "true");
  const [date, time] = formatDate(lead.created_at);
  return el("tr", { className: "lead-row", onclick: () => showLead(lead.lead_id, open) },
    el("td", {}, contact),
    el("td", { className: "company", textContent: x.company_name || x.company_domain || "—" }),
    el("td", { textContent: labelFor(x.intent) }),
    el("td", {}, lead.processing ? badge("PROCESSING") : badge(lead.status)),
    el("td", { className: "delivery " + lead.webhook_status, textContent: labelFor(lead.webhook_status) }),
    el("td", { className: "received" }, date, el("small", { textContent: time })),
    el("td", {}, icon("chevron", "row-arrow")));
}

function emptyRow(glyph, title, description, action) {
  const cell = el("td", { colSpan: 7, className: "empty" },
    icon(glyph, "metric-icon violet"), el("h3", { textContent: title }), el("p", { textContent: description }));
  if (action) cell.append(action);
  return el("tr", {}, cell);
}

function clearFilters() {
  $("search").value = "";
  setFilter("");
  $("search").focus();
}

function renderLeads() {
  const terms = $("search").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const all = leads || [];
  const statusLeads = statusPage?.filter === filter ? statusPage.rows
    : all.filter((lead) => !filter || lead.status === filter);
  const visible = statusLeads.filter(({ extracted, source, raw_text }) => {
    if (!terms.length) return true;
    const searchable = [extracted.contact_name, extracted.email, extracted.company_name,
      extracted.company_domain, extracted.intent, SOURCES[source], raw_text].join(" ").toLowerCase();
    return terms.every((term) => searchable.includes(term));
  });
  if (leads) {
    $("count-total").textContent = all.length;
    $("count-review").textContent = all.filter((lead) => lead.status === "NEEDS_REVIEW").length;
    $("count-qualified").textContent = all.filter((lead) => lead.status === "AUTO_QUALIFIED").length;
    $("count-approved").textContent = all.filter((lead) => lead.status === "APPROVED").length;
  }
  $("export").disabled = exporting || !statusLeads.length;
  let rows = visible.map(leadRow);
  if (!rows.length) {
    if (!leads && listError) {
      rows = [emptyRow("refresh", "Couldn’t load leads", listError, button("Try again", "secondary", refreshLeads))];
    } else if (!leads) {
      rows = [emptyRow("refresh", "Loading leads…", "Fetching the current lead queue.")];
    } else if (terms.length || filter) {
      rows = [emptyRow("search", "No matching leads", "Clear your search and status filter to see all leads.",
        button("Clear filters", "secondary", clearFilters))];
    } else {
      rows = [emptyRow("inbox", "Your inbox is empty", "Add an inquiry or import a CSV to start triaging leads.",
        button("Add your first lead", "secondary", () => openDialog("intake-dialog"), "plus"))];
    }
  }
  $("leads").replaceChildren(...rows);
  $("queue-count").textContent = leads
    ? `Showing ${visible.length} of ${all.length} ${all.length === 1 ? "lead" : "leads"}${all.length >= LIST_LIMIT ? " · Counts reflect the latest 1,000 leads" : ""}${listError ? " · Refresh failed" : ""}`
    : listError ? "Lead count unavailable" : "Loading lead count";
  showText($("page-error"), leads && listError ? listError : "");
}

async function refreshLeads() {
  const refresh = $("refresh");
  if (refresh.disabled) return;
  const done = pending(refresh, "Refreshing…");
  try { await loadLeads(); }
  finally { done(); }
}

function detailBlock(title, value) {
  return el("details", { className: "detail-block" }, el("summary", { textContent: title }),
    el("pre", { textContent: typeof value === "string" ? value : JSON.stringify(value, null, 2) }));
}

function renderDetail(lead) {
  const x = lead.extracted;
  const review = lead.status === "NEEDS_REVIEW";
  const title = x.contact_name || x.company_name || x.email || "Lead details";
  const close = el("button", { type: "button", className: "icon-button", onclick: () => detail.close() }, icon("x"));
  close.setAttribute("aria-label", "Close");
  const heading = el("header", { className: "dialog-header" },
    el("div", {}, el("h2", { id: "detail-title", textContent: title }),
      el("p", { textContent: `${SOURCES[lead.source] || labelFor(lead.source)} · ${formatDate(lead.created_at).join(" ")}` })),
    close);
  const fields = el(review ? "div" : "dl", { className: review ? "field-grid" : "detail-values" });
  const inputs = {};
  for (const [key, label] of Object.entries(FIELDS)) {
    const className = key === "summary" ? "full" : "";
    if (!review) {
      const value = CHOICES[key] ? labelFor(x[key]) : x[key] || "—";
      fields.append(el("div", { className }, el("dt", { textContent: label }), el("dd", { textContent: value })));
      continue;
    }
    let input;
    if (CHOICES[key]) {
      input = el("select", {}, ...CHOICES[key].map((value) => el("option", { value, textContent: labelFor(value) })));
    } else {
      input = key === "summary" ? el("textarea", { rows: 3 }) : el("input", { type: key === "email" ? "email" : "text" });
    }
    input.value = x[key] || "";
    inputs[key] = input;
    fields.append(el("label", { className }, label, input));
  }

  const status = el("p", { className: "inline-error", hidden: true });
  status.setAttribute("role", "alert");
  const footer = el("footer", { className: "dialog-footer" }, button("Close", "secondary", () => detail.close()));
  const action = (label, working, path, style, getBody) => {
    const control = button(label, style, async () => {
      const json = getBody?.();
      if (getBody && !json) return;
      const controls = [...footer.querySelectorAll("button")].slice(1);
      for (const item of controls) item.disabled = true;
      const done = pending(control, working);
      showText(status);
      try {
        const updated = await api(`/api/leads/${lead.lead_id}/${path}`, { method: "POST", json });
        if (detail.open && detail.dataset.leadId === lead.lead_id) {
          renderDetail(updated);
          detail.scrollTop = 0;
          detail.querySelector(".icon-button").focus();
        } else {
          notify(path === "retry-webhook" ? `Webhook: ${labelFor(updated.webhook_status)}.`
            : `Lead ${labelFor(updated.status).toLowerCase()}.`);
        }
        await loadLeads();
      } catch (error) {
        if (status.isConnected && detail.open) {
          showText(status, error.message);
          status.scrollIntoView({ block: "nearest" });
        } else {
          showText($("page-error"), error.message);
        }
      } finally {
        done();
        for (const item of controls) item.disabled = false;
      }
    });
    return control;
  };
  if (review) {
    footer.append(action("Reject", "Rejecting…", "reject", "danger"),
      action("Approve lead", "Approving…", "approve", "primary", () => {
        if (!inputs.email.reportValidity()) return null;
        const extracted = { ...x };
        for (const [key, input] of Object.entries(inputs)) {
          extracted[key] = input.value.trim() || (key === "summary" ? "" : null);
        }
        return { extracted };
      }));
  }
  if (["AUTO_QUALIFIED", "APPROVED"].includes(lead.status)) {
    footer.append(action("Retry webhook", "Retrying…", "retry-webhook", "secondary"));
  }

  const raw = detailBlock("Original inquiry", lead.raw_text);
  raw.open = true;
  detail.dataset.leadId = lead.lead_id;
  detail.replaceChildren(heading, el("div", { className: "dialog-body lead-body" },
    el("div", { className: "detail-meta" }, badge(lead.processing ? "PROCESSING" : lead.status),
      `Webhook: ${labelFor(lead.webhook_status)}`, `Confidence: ${Math.round((x.confidence_score || 0) * 100)}%`),
    el("p", { className: "routing", textContent: lead.routing_reason }),
    el("section", {}, el("h3", { textContent: "Extracted fields" }), fields), raw,
    detailBlock("Enrichment", lead.enrichment),
    detailBlock("Execution trace", lead.trace.map((item) => `${item.at}  [${item.step}]  ${item.detail}`).join("\n") || "No trace entries."),
    detailBlock("Webhook attempts", lead.webhook_attempts),
    detailBlock("Extracted JSON", x), status), footer);
}

async function showLead(id, opener, loadedLead) {
  const request = ++detailRequest;
  if (opener?.isConnected) opener.focus();
  showText($("page-error"));
  try {
    const lead = loadedLead || await api(`/api/leads/${encodeURIComponent(id)}`);
    if (request !== detailRequest || document.querySelector("dialog[open]")) return;
    detailOpener = opener;
    renderDetail(lead);
    detail.showModal();
    detail.scrollTop = 0;
  } catch (error) {
    if (request === detailRequest) showText($("page-error"), error.message);
  }
}

function updateCharacterCount() {
  $("char-count").textContent = `${$("raw").value.length.toLocaleString()} / 5,000`;
}

async function submitLead(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const error = form.querySelector(".inline-error");
  const raw = $("raw");
  const source = $("source");
  const text = raw.value.trim();
  showText(error);
  if (!text) {
    showText(error, "Enter a message to triage.");
    raw.focus();
    return;
  }
  const done = pending(event.submitter, "Triaging…");
  raw.readOnly = true;
  source.disabled = true;
  for (const preset of $("presets").children) preset.disabled = true;
  try {
    const lead = await api("/api/ingest", { method: "POST", json: { source: source.value, raw_text: text } });
    form.reset();
    updateCharacterCount();
    if (form.closest("dialog").open) {
      form.closest("dialog").close();
      showLead(lead.lead_id, document.querySelector('[data-open="intake-dialog"]'), lead);
    }
    notify(lead.duplicate ? "This message already exists. The existing lead was kept."
      : `Lead added · ${labelFor(lead.status)}`);
    await loadLeads();
  } catch (failure) {
    showText(form.closest("dialog").open ? error : $("page-error"), failure.message);
  } finally {
    done();
    raw.readOnly = false;
    source.disabled = false;
    for (const preset of $("presets").children) preset.disabled = false;
  }
}

const pause = (delay) => new Promise((resolve) => setTimeout(resolve, delay));

function renderBatch(batch) {
  const total = batch.rows.length;
  const done = batch.rows.filter((row) => !["PENDING", "PROCESSING"].includes(row.status)).length;
  const failed = batch.rows.filter((row) => row.status === "FAILED").length;
  const messages = { RUNNING: "Importing", COMPLETED: "Import complete", INTERRUPTED: "Import interrupted. Upload the file again to resume." };
  $("batch-result").hidden = false;
  $("progress").max = total || 1;
  $("progress").value = done;
  const summary = `${messages[batch.state] || labelFor(batch.state)} · ${done}/${total} processed · ${failed} failed`;
  if ($("batch-summary").textContent !== summary) $("batch-summary").textContent = summary;
  $("batch-rows").replaceChildren(...batch.rows.map((row) => el("li", { textContent:
    [`Row ${row.row}`, labelFor(row.status), row.lead_status && labelFor(row.lead_status), row.error]
      .filter(Boolean).join(" · ") })));
}

async function watchBatch(batch, error) {
  let failures = 0;
  renderBatch(batch);
  while (batch.state === "RUNNING") {
    await pause(failures ? 5000 : 1500);
    try {
      batch = await api(`/api/batches/${batch.batch_id}`);
      failures = 0;
      showText(error);
      renderBatch(batch);
    } catch (failure) {
      if (failure.status === 404 || ++failures >= 4) {
        throw new Error(`${failure.message} Import progress is unavailable. Refresh the inbox to check for imported leads.`);
      }
      showText(error, `${failure.message} Retrying progress check…`);
    }
  }
  await loadLeads();
  if (!$("import-dialog").open) notify($("batch-summary").textContent);
}

function pickFile(file) {
  if (!file) return;
  if (!/\.csv$/i.test(file.name)) throw new Error("Select a file with the .csv extension.");
  if (file.size > 1_000_000) throw new Error("CSV files must be 1 MB or smaller.");
}

async function submitCsv(event) {
  event.preventDefault();
  if (activeBatch) return;
  const form = event.currentTarget;
  const error = form.querySelector(".inline-error");
  const file = $("file");
  showText(error);
  try { pickFile(file.files[0]); }
  catch (failure) { showText(error, failure.message); return; }

  activeBatch = true;
  const done = pending(event.submitter, "Importing…");
  const data = new FormData();
  data.append("file", file.files[0]);
  file.disabled = true;
  $("batch-result").hidden = true;
  try {
    const batch = await api("/api/batches", { method: "POST", body: data });
    form.reset();
    await watchBatch(batch, error);
  } catch (failure) {
    showText(error, failure.message);
    if (!$("import-dialog").open) showText($("page-error"), failure.message);
  } finally {
    done();
    file.disabled = false;
    activeBatch = false;
  }
}

async function loadSettings() {
  const form = $("settings-form");
  if (form.dataset.saving) return;
  const request = ++settingsRequest;
  const error = form.querySelector(".inline-error");
  const save = form.querySelector('[type="submit"]');
  const input = $("webhook");
  showText(error);
  save.disabled = true;
  input.disabled = true;
  try {
    const settings = await api("/api/settings");
    if (request !== settingsRequest) return;
    input.value = settings.webhook_url;
    input.disabled = false;
    save.disabled = false;
  } catch (failure) {
    if (request === settingsRequest) showText(error, `${failure.message} Reopen settings to try again.`);
  }
}

async function submitSettings(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const error = form.querySelector(".inline-error");
  const done = pending(event.submitter, "Saving…");
  const input = $("webhook");
  form.dataset.saving = "true";
  showText(error);
  input.readOnly = true;
  try {
    const data = await api("/api/settings", { method: "PUT", json: { webhook_url: input.value.trim() } });
    input.value = data.webhook_url;
    $("settings-dialog").close();
    notify(data.webhook_url ? "Webhook settings saved." : "Webhook delivery disabled.");
  } catch (failure) {
    showText($("settings-dialog").open ? error : $("page-error"), failure.message);
  } finally {
    done();
    delete form.dataset.saving;
    input.readOnly = false;
  }
}

for (const node of document.querySelectorAll("[data-icon]")) drawIcon(node, node.dataset.icon);
for (const control of document.querySelectorAll("[data-open]")) {
  control.addEventListener("click", () => openDialog(control.dataset.open));
}
for (const control of document.querySelectorAll("[data-close]")) {
  control.addEventListener("click", () => control.closest("dialog").close());
}
detail.addEventListener("close", () => {
  if (detail.open || document.querySelector("dialog[open]")) return;
  const row = [...$("leads").querySelectorAll(".contact-link")]
    .find((link) => link.dataset.leadId === detailOpener?.dataset.leadId);
  const target = detailOpener?.isConnected ? detailOpener : row || document.querySelector('[data-open="intake-dialog"]');
  target.focus();
});
for (const [value, label] of FILTERS) {
  const control = el("button", { type: "button", className: "filter", textContent: label, onclick: () => setFilter(value) });
  control.dataset.status = value;
  $("filters").append(control);
}
for (const metric of document.querySelectorAll(".metric")) {
  metric.addEventListener("click", () => setFilter(metric.dataset.status));
}
for (const [label, source, text] of PRESETS) {
  $("presets").append(button(label, "secondary", () => {
    $("source").value = source;
    $("raw").value = text;
    updateCharacterCount();
    $("raw").focus();
  }));
}

const zone = $("upload-zone");
zone.addEventListener("dragover", (event) => {
  event.preventDefault();
  if (!activeBatch) zone.classList.add("dragging");
});
zone.addEventListener("dragleave", (event) => {
  if (!zone.contains(event.relatedTarget)) zone.classList.remove("dragging");
});
zone.addEventListener("drop", (event) => {
  event.preventDefault();
  zone.classList.remove("dragging");
  if (activeBatch || !event.dataTransfer.files.length) return;
  const error = $("csv-form").querySelector(".inline-error");
  try {
    if (event.dataTransfer.files.length > 1) throw new Error("Import one CSV file at a time.");
    pickFile(event.dataTransfer.files[0]);
    $("file").files = event.dataTransfer.files;
    showText(error);
  } catch (failure) {
    showText(error, failure.message);
  }
});
$("file").addEventListener("change", () => showText($("csv-form").querySelector(".inline-error")));
$("search").addEventListener("input", renderLeads);
$("raw").addEventListener("input", updateCharacterCount);
$("lead-form").addEventListener("submit", submitLead);
$("csv-form").addEventListener("submit", submitCsv);
$("settings-form").addEventListener("submit", submitSettings);
$("refresh").addEventListener("click", refreshLeads);
$("export").addEventListener("click", async () => {
  const exportButton = $("export");
  exporting = true;
  const done = pending(exportButton, "Exporting…");
  const query = filter ? `?status=${encodeURIComponent(filter)}` : "";
  let exportError;
  showText($("page-error"));
  try {
    const response = await fetch("/api/export.csv" + query);
    if (!response.ok) {
      const data = await response.json().catch(() => null);
      throw new Error(data?.error || `CSV export failed (HTTP ${response.status}).`);
    }
    const url = URL.createObjectURL(await response.blob());
    const link = el("a", { href: url, download: "leads.csv", hidden: true });
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    exportError = error.message;
  } finally {
    exporting = false;
    done();
    renderLeads();
    if (exportError) showText($("page-error"), exportError);
  }
});
setFilter("");
loadLeads();
