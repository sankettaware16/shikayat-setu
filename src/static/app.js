// Shikayat Setu front end. Talks to the API in src/app.py; all text is inserted as text, never as HTML.

const STRINGS = {
  en: {
    tagline: "Write your complaint in your own language. It reaches the right department.",
    tabCitizen: "File a complaint", tabOfficer: "Officer desk", tabAbout: "How it works",
    formTitle: "Tell us what is wrong",
    formHint: "Any of 22 Indian languages or English. Typing Hindi in English letters works too.",
    placeholder: "Example: हमारे मोहल्ले में तीन दिन से नल में पानी नहीं आ रहा है...",
    wardLabel: "Your area (optional)", anyWard: "Not sure / not listed",
    check: "Check my complaint", clear: "Clear",
    samplesTitle: "Or try an unseen sample complaint", moreSamples: "Show others",
    resultEmpty: "Your complaint's department, urgency and any earlier reports of the same problem will show here.",
    goesTo: "This goes to", urgent: "Urgent", needsReview: "An officer will double-check the department",
    urgentNote: "This looks like an immediate danger. It will be shown at the top of the officer's list.",
    dupTitle: (n) => `This problem is already reported (${n} ${n === 1 ? "report" : "reports"} so far)`,
    dupHint: "Adding your report shows the department how many people are affected.",
    join: "Yes, same problem. Add my report", separate: "No, mine is a different problem",
    submit: "Submit complaint", whyTitle: "Why: the known problem types closest to what you wrote",
    doneJoined: (c, i, n) => `Complaint #${c} added to issue #${i}. It now has ${n} reports.`,
    doneNew: (c, i) => `Complaint #${c} registered as new issue #${i}.`,
    match: "match", checking: "Checking...",
    followsIssue: "Earlier reports of this same problem are already with this department, so yours goes there too.",
  },
  hi: {
    tagline: "अपनी भाषा में शिकायत लिखें। वह सही विभाग तक पहुँचेगी।",
    tabCitizen: "शिकायत दर्ज करें", tabOfficer: "अधिकारी डेस्क", tabAbout: "यह कैसे काम करता है",
    formTitle: "बताइए, क्या समस्या है",
    formHint: "22 भारतीय भाषाओं या अंग्रेज़ी में से किसी में भी लिखें। अंग्रेज़ी अक्षरों में हिंदी भी चलेगी।",
    placeholder: "उदाहरण: हमारे मोहल्ले में तीन दिन से नल में पानी नहीं आ रहा है...",
    wardLabel: "आपका इलाका (ज़रूरी नहीं)", anyWard: "पता नहीं / सूची में नहीं",
    check: "मेरी शिकायत जाँचें", clear: "मिटाएँ",
    samplesTitle: "या एक नमूना शिकायत आज़माएँ", moreSamples: "और दिखाएँ",
    resultEmpty: "आपकी शिकायत का विभाग, उसकी गंभीरता और उसी समस्या की पहले की शिकायतें यहाँ दिखेंगी।",
    goesTo: "यह शिकायत यहाँ जाएगी", urgent: "अति आवश्यक", needsReview: "अधिकारी विभाग की दोबारा जाँच करेंगे",
    urgentNote: "यह तुरंत ख़तरे का मामला लगता है। इसे अधिकारी की सूची में सबसे ऊपर दिखाया जाएगा।",
    dupTitle: (n) => `यह समस्या पहले से दर्ज है (अब तक ${n} शिकायतें)`,
    dupHint: "अपनी शिकायत जोड़ने से विभाग को पता चलता है कि कितने लोग परेशान हैं।",
    join: "हाँ, यही समस्या है। मेरी शिकायत जोड़ें", separate: "नहीं, मेरी समस्या अलग है",
    submit: "शिकायत दर्ज करें", whyTitle: "क्यों: आपकी शिकायत से सबसे मिलती-जुलती ज्ञात समस्याएँ",
    doneJoined: (c, i, n) => `शिकायत #${c} मामले #${i} में जोड़ दी गई। अब इसमें ${n} शिकायतें हैं।`,
    doneNew: (c, i) => `शिकायत #${c} नए मामले #${i} के रूप में दर्ज हुई।`,
    match: "मेल", checking: "जाँच हो रही है...",
    followsIssue: "इसी समस्या की पहले की शिकायतें इस विभाग के पास हैं, इसलिए आपकी शिकायत भी वहीं जाएगी।",
  },
};

const LANG_LABELS = { en: "English", hi: "हिन्दी", mr: "मराठी", bn: "বাংলা", ta: "தமிழ்", te: "తెలుగు", gu: "ગુજરાતી",
  kn: "ಕನ್ನಡ", ml: "മലയാളം", pa: "ਪੰਜਾਬੀ", or: "ଓଡ଼ିଆ", ur: "اردو", as: "অসমীয়া", "hi-Latn": "Hinglish" };

let lang = "en";
let meta = { departments: [], wards: [] };
let view = "all";
let lastAnalysis = null;
const t = (key) => STRINGS[lang][key];
const $ = (id) => document.getElementById(id);

function h(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value !== false && value != null) node.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child != null && child !== false) node.append(child.nodeType ? child : String(child));
  }
  return node;
}

async function api(path, body) {
  const response = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    const message = typeof detail.detail === "string" ? detail.detail : "Please write a little more about the problem.";
    throw new Error(message);
  }
  return response.json();
}

function toast(message) {
  const node = $("toast");
  node.textContent = message;
  node.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { node.hidden = true; }, 4500);
}

const dept = (id) => meta.departments.find((d) => d.id === id) || { name: id, name_hi: "" };
const deptLabel = (id) => (lang === "hi" ? dept(id).name_hi : dept(id).name);
const percent = (value) => `${Math.round(value * 100)}%`;

// ---- interface language ------------------------------------------------------------------------
function applyLanguage() {
  document.querySelectorAll("[data-i18n]").forEach((node) => {
    if (node.id === "result" && !node.classList.contains("empty")) return;
    node.textContent = t(node.dataset.i18n);
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((node) => {
    node.placeholder = t(node.dataset.i18nPlaceholder);
  });
  $("langToggle").textContent = lang === "en" ? "हिन्दी" : "English";
  $("ward").firstChild.textContent = t("anyWard");
  if (lastAnalysis) renderAnalysis(lastAnalysis);
}

// ---- citizen page --------------------------------------------------------------------------------
function quote(text, tags) {
  return h("div", { class: "quote" }, h("div", { class: "meta" }, tags), h("p", { dir: "auto" }, text));
}

function renderAnalysis(result, submitted) {
  lastAnalysis = submitted ? null : result;
  const box = $("result");
  box.className = "";
  box.replaceChildren();
  // A repeat follows the department of the issue it joins, which earlier reports already settled.
  const joined = submitted ? (submitted.joined_existing_issue && submitted.issue) : (result.duplicate && result.duplicate.issue);
  const d = dept(joined ? joined.department : result.department);

  box.append(h("div", { class: "result-head" },
    h("div", {},
      h("div", { class: "kicker" }, t("goesTo")),
      h("div", { class: "dept-name" }, lang === "hi" ? d.name_hi : d.name),
      h("div", { class: "dept-native" }, lang === "hi" ? d.name : d.name_hi)),
    h("div", { class: "badges" },
      result.urgent && h("span", { class: "tag urgent" }, t("urgent")),
      h("span", { class: "tag" }, result.script))));

  box.append(h("div", { class: "bars" }, result.ranking.map((row) =>
    h("div", { class: "bar-row" },
      h("span", {}, deptLabel(row.department)),
      h("div", { class: "bar" }, h("span", { style: `width:${percent(row.score)}` })),
      h("span", { class: "num" }, percent(row.score))))));

  if (joined && joined.department !== result.department) box.append(h("div", { class: "notice" }, t("followsIssue")));
  else if (result.needs_review) box.append(h("div", { class: "notice" }, t("needsReview")));
  if (result.urgent) box.append(h("div", { class: "notice urgent" }, t("urgentNote"),
    result.urgent_signal && h("div", { class: "hint" }, `“${result.urgent_signal}” · ${percent(result.urgent_score)} ${t("match")}`)));

  if (submitted) {
    const issue = submitted.issue;
    box.append(h("div", { class: "notice done" }, h("h3", {}, submitted.joined_existing_issue
      ? t("doneJoined")(submitted.complaint_id, issue.id, issue.reports)
      : t("doneNew")(submitted.complaint_id, issue.id))));
  } else if (result.duplicate) {
    const issue = result.duplicate.issue;
    box.append(h("div", { class: "notice dup" },
      h("h3", {}, t("dupTitle")(issue.reports)),
      h("p", { class: "hint" }, t("dupHint")),
      issue.complaints.slice(0, 3).map((c) => quote(c.text, [
        h("span", { class: "tag" }, c.script), c.ward && h("span", { class: "tag" }, c.ward)])),
      h("div", { class: "row actions" },
        h("button", { class: "primary", onclick: () => submitComplaint(false) }, t("join")),
        h("button", { class: "ghost", onclick: () => submitComplaint(true) }, t("separate")))));
  } else {
    box.append(h("div", { class: "row actions" },
      h("button", { class: "primary", onclick: () => submitComplaint(false) }, t("submit"))));
  }

  box.append(h("div", { class: "section-label" }, t("whyTitle")));
  result.ranking.forEach((row) => box.append(quote(row.line, [
    h("span", { class: "tag accent" }, deptLabel(row.department)),
    h("span", { class: "tag" }, `${percent(row.score)} ${t("match")}`)])));
}

async function checkComplaint() {
  const text = $("text").value.trim();
  if (text.length < 3) { $("text").focus(); return; }
  const button = $("checkBtn");
  button.disabled = true;
  button.textContent = t("checking");
  try {
    renderAnalysis(await api("/api/analyze", { text, ward: $("ward").value || null }));
    if (window.innerWidth < 900) $("resultCard").scrollIntoView({ behavior: "smooth" });
  } catch (error) {
    toast(error.message);
  } finally {
    button.disabled = false;
    button.textContent = t("check");
  }
}

async function submitComplaint(forceNew) {
  try {
    const result = await api("/api/complaints", {
      text: $("text").value.trim(), ward: $("ward").value || null, force_new: forceNew });
    renderAnalysis(result, result);
    loadSamples();
  } catch (error) {
    toast(error.message);
  }
}

async function loadSamples() {
  const samples = await api("/api/samples?n=5");
  $("sampleList").replaceChildren(...samples.map((sample) =>
    h("button", { class: "sample", onclick: () => {
      $("text").value = sample.text;
      $("ward").value = sample.ward || "";
      checkComplaint();
    } },
      h("span", { class: "tag" }, LANG_LABELS[sample.lang] || sample.lang),
      h("span", { class: "text", dir: "auto" }, sample.text))));
}

// ---- officer desk --------------------------------------------------------------------------------
function tile(value, label, kind = "") {
  return h("div", { class: `tile ${kind}` }, h("div", { class: "value" }, value), h("div", { class: "label" }, label));
}

function issueCard(issue) {
  const select = h("select", { "aria-label": "Department" }, meta.departments.map((d) =>
    h("option", { value: d.id, selected: d.id === issue.department }, d.name)));
  const act = (path, body, message) => async () => {
    try {
      await api(path, body);
      toast(message);
      loadDesk();
    } catch (error) { toast(error.message); }
  };
  const reports = issue.complaints;
  return h("article", { class: `issue ${issue.urgent ? "urgent" : ""}` },
    h("div", { class: "issue-head" },
      h("span", { class: "dept" }, dept(issue.department).name),
      h("span", { class: "where" }, `${issue.ward || "Area not given"} · issue #${issue.id}`),
      issue.urgent && h("span", { class: "tag urgent" }, "Urgent"),
      issue.needs_review && h("span", { class: "tag review" }, "Needs review"),
      issue.verified ? h("span", { class: "tag ok" }, "Verified by officer")
        : h("span", { class: "tag accent" }, `Routed by the desk · ${percent(issue.match_score || 0)} match`),
      issue.reports > 1 && h("span", { class: "tag" }, `${issue.reports} reports`),
      issue.scripts.map((script) => h("span", { class: "tag" }, script))),
    h("p", { class: "lead", dir: "auto" }, reports[0].text),
    reports.length > 1 && h("details", {},
      h("summary", {}, `Show the other ${reports.length - 1} ${reports.length === 2 ? "report" : "reports"} of this issue`),
      reports.slice(1).map((c) => quote(c.text, [
        h("span", { class: "tag" }, c.script),
        c.duplicate_similarity && h("span", { class: "tag accent" }, `${percent(c.duplicate_similarity)} match`),
        c.duplicate_similarity && h("button", { class: "link",
          onclick: act(`/api/complaints/${c.id}/split`, {}, "Moved out as a separate issue.") }, "Not the same problem")]))),
    h("div", { class: "issue-actions" },
      select,
      h("button", { class: "primary small", onclick: () => act(`/api/issues/${issue.id}/confirm`,
        { department: select.value }, "Department confirmed.")() },
        issue.verified ? "Change department" : "Confirm department"),
      h("button", { class: "ghost small", onclick: act(`/api/issues/${issue.id}/urgent`,
        { urgent: !issue.urgent }, issue.urgent ? "Urgent flag removed." : "Marked urgent.") },
        issue.urgent ? "Not urgent" : "Mark urgent"),
      h("button", { class: "ghost small", onclick: act(`/api/issues/${issue.id}/resolve`, {}, "Issue resolved.") },
        "Mark resolved")));
}

async function loadDesk() {
  const { issues, summary } = await api("/api/issues");
  $("tiles").replaceChildren(
    tile(summary.open_issues, "open issues"),
    tile(summary.open_reports, "complaints received"),
    tile(summary.repeats_grouped, "repeats grouped into issues"),
    tile(summary.urgent, "urgent", "urgent"),
    tile(summary.needs_review, "need review", "review"),
    tile(summary.new, "new, waiting for an officer"));

  const filter = $("deptFilter");
  const chosen = filter.value;
  filter.replaceChildren(h("option", { value: "" }, `All departments (${summary.open_issues})`),
    ...meta.departments.map((d) => h("option", { value: d.id }, `${d.name} (${summary.per_department[d.id] || 0})`)));
  filter.value = chosen;

  const tests = { all: () => true, new: (i) => !i.verified, urgent: (i) => i.urgent,
    review: (i) => i.needs_review, repeats: (i) => i.reports > 1 };
  const shown = issues.filter((i) => (!chosen || i.department === chosen) && tests[view](i));
  $("issues").replaceChildren(...(shown.length ? shown.slice(0, 60).map(issueCard)
    : [h("div", { class: "card empty" }, view === "new"
      ? "No new complaints yet. Use “Bring in 12 sample complaints”, or file one from the first tab."
      : "Nothing matches this filter.")]));
}

async function loadModelCalls() {
  const stats = await api("/api/model-calls");
  $("modelCalls").replaceChildren(
    tile(stats.api_calls, "API calls to Param 2 Embedding"),
    tile(stats.texts_sent, "texts embedded"),
    tile(stats.cache_hits, "answered from cache"),
    tile(stats.dimensions, "numbers per text"));
}

async function loadCatalogue() {
  const { catalogue, urgent_signals: signals } = await api("/api/catalogue");
  const select = $("catalogueDept");
  if (!select.options.length) {
    select.replaceChildren(...meta.departments.map((d) => h("option", { value: d.id }, d.name)),
      h("option", { value: "__urgent" }, "Urgent signals (all departments)"));
  }
  const lines = select.value === "__urgent" ? signals : catalogue[select.value] || [];
  $("catalogueLines").replaceChildren(...lines.map((line) => h("li", { dir: "auto" }, line)));
  $("catalogueForm").hidden = select.value === "__urgent";
}

// ---- wiring --------------------------------------------------------------------------------------
document.querySelectorAll(".tab").forEach((tab) => tab.addEventListener("click", () => {
  document.querySelectorAll(".tab").forEach((node) => node.classList.toggle("active", node === tab));
  document.querySelectorAll(".panel").forEach((node) => node.classList.toggle("active", node.id === tab.dataset.tab));
  if (tab.dataset.tab === "officer") loadDesk();
  if (tab.dataset.tab === "about") { loadModelCalls(); loadCatalogue(); }
}));

document.querySelectorAll("#viewChips .chip").forEach((chip) => chip.addEventListener("click", () => {
  view = chip.dataset.view;
  document.querySelectorAll("#viewChips .chip").forEach((node) => node.classList.toggle("active", node === chip));
  loadDesk();
}));

$("langToggle").addEventListener("click", () => { lang = lang === "en" ? "hi" : "en"; applyLanguage(); });
$("checkBtn").addEventListener("click", checkComplaint);
$("clearBtn").addEventListener("click", () => {
  $("text").value = "";
  lastAnalysis = null;
  const box = $("result");
  box.className = "empty";
  box.textContent = t("resultEmpty");
});
$("moreSamples").addEventListener("click", loadSamples);
$("deptFilter").addEventListener("change", loadDesk);
$("catalogueDept").addEventListener("change", loadCatalogue);
$("catalogueAdd").addEventListener("click", async () => {
  const input = $("catalogueText");
  try {
    await api("/api/catalogue", { department: $("catalogueDept").value, text: input.value.trim() });
    input.value = "";
    toast("Added. New complaints are matched against this line from now on.");
    loadCatalogue();
    loadModelCalls();
  } catch (error) { toast("Write the problem in a few words (at least 5 letters)."); }
});
$("simulateBtn").addEventListener("click", async (event) => {
  event.target.disabled = true;
  try {
    const result = await api("/api/simulate?n=12", {});
    toast(`${result.submitted} complaints routed. ${result.joined_existing} were repeats and joined an existing issue.`);
    document.querySelector('#viewChips [data-view="new"]').click();
  } catch (error) { toast(error.message); }
  event.target.disabled = false;
});
$("resetBtn").addEventListener("click", async () => {
  await api("/api/reset", {});
  toast("Demo reset to the verified history.");
  loadDesk();
});

(async function start() {
  meta = await api("/api/meta");
  $("ward").replaceChildren(h("option", { value: "" }, t("anyWard")),
    ...meta.wards.map((ward) => h("option", { value: ward }, ward)));
  loadSamples();
})();
