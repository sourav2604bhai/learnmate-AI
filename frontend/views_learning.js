import { api } from "./api.js";
import {
  escapeHtml,
  mountQuizRunner,
  renderAiSourceBadge,
  renderEmptyState,
  renderErrorBox,
  showToast,
} from "./components.js";

export async function renderDashboardView(container, { state, setView, refreshGlobalHeader }) {
  const [progressData, analytics, plannerData] = await Promise.all([
    refreshGlobalHeader(),
    api.getAnalyticsOverview(),
    api.getPlannerTasks(),
  ]);

  const p = progressData.progress;
  const student = progressData.student;
  const upcomingRev = analytics.upcoming_revision || [];
  const quickTasks = plannerData.tasks || [];
  const weakTopics = analytics.weak_topics || [];
  const recentMats = analytics.recent_materials || [];
  const recentSums = analytics.recent_summaries || [];
  const weekly = analytics.weekly_activity || [];
  const maxEvents = Math.max(1, ...weekly.map((d) => Number(d.events) || 0));

  const greeting = (() => {
    const h = new Date().getHours();
    return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
  })();
  document.getElementById("page-title").textContent = `${greeting}, ${student.display_name.split(" ")[0]}`;
  document.getElementById("page-subtitle").textContent =
    "Upload Your Notes. Understand Every Concept. Learn Smarter.";

  const todayStr = new Date().toISOString().slice(0, 10);
  const todaysGoals = upcomingRev.filter((t) => t.scheduled_date <= todayStr);

  container.innerHTML = `
    <section class="dash-welcome-panel">
      <div class="dash-welcome-copy">
        <span class="dash-eyebrow"><span class="dash-live-dot"></span> LEARNMATE AI 2.0 · ${p.streak_days || 0} DAY STREAK</span>
        <h2>Upload Your Notes. <span>Master Every Concept.</span></h2>
        <p>Study from your PDFs &amp; notes with Gemini AI explanations, smart summaries, spaced flashcards, and personalized revision schedules.</p>
        <div class="dash-welcome-actions">
          <button class="btn btn-primary" data-nav="vault">Open Study Vault →</button>
          <button class="btn btn-quiet" data-nav="tutor">Ask AI Tutor</button>
          <button class="btn btn-quiet" data-nav="practice">Practice Arena</button>
        </div>
      </div>
      <div class="dash-welcome-orbit" aria-hidden="true">
        <div class="orbit-ring orbit-ring-one"></div><div class="orbit-ring orbit-ring-two"></div>
        <div class="orbit-core"><span>✦</span></div>
      </div>
    </section>

    <section class="dash-stat-grid" aria-label="Learning snapshot">
      <article class="dash-stat-card">
        <div class="dash-stat-top"><span class="dash-stat-icon icon-violet">📄</span><span class="dash-stat-label">STUDY MATERIALS</span></div>
        <strong>${p.total_materials || 0}</strong>
        <small>${p.total_summaries || 0} saved AI summaries</small>
      </article>
      <article class="dash-stat-card">
        <div class="dash-stat-top"><span class="dash-stat-icon icon-blue">◉</span><span class="dash-stat-label">MODULES COMPLETED</span></div>
        <strong>${p.completed_lessons || 0} / ${p.total_lessons || 0}</strong>
        <small>${p.lesson_progress_pct || 0}% course progress</small>
        <div class="dash-mini-track"><span style="width:${p.lesson_progress_pct || 0}%"></span></div>
      </article>
      <article class="dash-stat-card">
        <div class="dash-stat-top"><span class="dash-stat-icon icon-teal">✓</span><span class="dash-stat-label">QUIZ PERFORMANCE</span></div>
        <strong>${p.avg_quiz_score_pct || 0}%</strong>
        <small>${p.total_quizzes || 0} quiz attempts · ${p.total_xp || 0} XP</small>
      </article>
      <article class="dash-stat-card">
        <div class="dash-stat-top"><span class="dash-stat-icon icon-amber">🔥</span><span class="dash-stat-label">LEARNING STREAK</span></div>
        <strong>${p.streak_days || 0} days</strong>
        <small>Longest: ${p.longest_streak || 0}d · ${p.due_flashcards || 0} cards due</small>
      </article>
    </section>

    <section class="dash-main-grid">
      <article class="dash-panel">
        <div class="dash-panel-heading">
          <div>
            <span class="dash-section-kicker">TODAY &amp; UPCOMING</span>
            <h3>Revision &amp; Study Goals</h3>
            <p>${todaysGoals.length} scheduled for today · ${quickTasks.filter((t) => !t.completed).length} planner tasks</p>
          </div>
          <button class="btn btn-secondary btn-sm" data-nav="planner">Revision Planner ↗</button>
        </div>
        <div class="dash-task-list">
          ${
            upcomingRev.length
              ? upcomingRev.slice(0, 4).map((t) => `
                <label class="dash-task-row ${t.completed ? "is-complete" : ""}">
                  <input type="checkbox" class="dash-rev-chk" data-id="${t.id}" ${t.completed ? "checked" : ""} />
                  <span class="dash-task-check" aria-hidden="true">✓</span>
                  <span class="dash-task-title">${escapeHtml(t.subject)}: ${escapeHtml(t.topic)} <small class="muted">(${escapeHtml(t.scheduled_date)} · ${t.duration_minutes}m)</small></span>
                  <span class="dash-priority ${t.priority === "high" ? "priority-high" : ""}">${escapeHtml(t.priority)}</span>
                </label>`).join("")
              : quickTasks.length
              ? quickTasks.slice(0, 4).map((t) => `
                <label class="dash-task-row ${t.completed ? "is-complete" : ""}">
                  <input type="checkbox" class="dash-task-chk" data-id="${t.id}" ${t.completed ? "checked" : ""} />
                  <span class="dash-task-check" aria-hidden="true">✓</span>
                  <span class="dash-task-title">${escapeHtml(t.title)}</span>
                  <span class="dash-priority ${t.priority === "high" ? "priority-high" : ""}">${escapeHtml(t.priority)}</span>
                </label>`).join("")
              : renderEmptyState({
                  icon: "📅",
                  title: "No study goals scheduled",
                  subtitle: "Create an AI Revision Plan or add a quick study task.",
                  actionLabel: "Open Revision Planner",
                  actionAttr: 'data-nav="planner"',
                })
          }
        </div>
      </article>

      <article class="dash-panel">
        <div class="dash-panel-heading">
          <div>
            <span class="dash-section-kicker">WEEKLY PROGRESS</span>
            <h3>7-Day Study Activity</h3>
            <p>Quizzes, uploads, summaries, reviews &amp; tutor sessions.</p>
          </div>
          <button class="btn btn-secondary btn-sm" data-nav="analytics">Analytics ↗</button>
        </div>
        <div class="weekly-chart">
          ${weekly
            .map((d) => {
              const h = Math.max(8, Math.round(((Number(d.events) || 0) / maxEvents) * 100));
              const label = d.date.slice(5);
              return `
                <div class="weekly-bar-col" title="${escapeHtml(d.date)}: ${d.events} actions">
                  <div class="weekly-bar-track"><div class="weekly-bar-fill" style="height:${h}%"></div></div>
                  <span>${escapeHtml(label)}</span>
                </div>
              `;
            })
            .join("")}
        </div>
        <div style="margin-top:14px;">
          <strong>Weakest Topics:</strong>
          ${
            weakTopics.length
              ? `<div class="chip-row">${weakTopics
                  .slice(0, 3)
                  .map(
                    (wt) =>
                      `<button type="button" class="btn btn-secondary btn-sm dash-weak-btn" data-topic="${escapeHtml(wt.topic_tag)}">${escapeHtml(wt.topic_tag)} (${wt.avg_accuracy}%)</button>`
                  )
                  .join("")}</div>`
              : `<span class="muted"> None flagged right now.</span>`
          }
        </div>
      </article>
    </section>

    <section class="dash-bottom-grid">
      <article class="dash-panel">
        <div class="dash-panel-heading">
          <div>
            <span class="dash-section-kicker">RECENT STUDY VAULT</span>
            <h3>Recently Uploaded Notes</h3>
          </div>
          <button class="btn btn-secondary btn-sm" data-nav="vault">Study Vault ↗</button>
        </div>
        <div class="list-stack">
          ${
            recentMats.length
              ? recentMats
                  .map(
                    (m) => `
                  <div class="list-item">
                    <div>
                      <strong>${escapeHtml(m.title)}</strong>
                      <div class="muted">${escapeHtml(m.subject)} · ${m.page_count}p · ${m.word_count} words</div>
                    </div>
                    <button type="button" class="btn btn-secondary btn-sm dash-open-mat" data-id="${m.id}">Ask Tutor</button>
                  </div>`
                  )
                  .join("")
              : `<div class="muted">No uploaded notes yet. Upload a PDF or TXT in Study Vault.</div>`
          }
        </div>
      </article>

      <article class="dash-panel">
        <div class="dash-panel-heading">
          <div>
            <span class="dash-section-kicker">RECENT SUMMARIES &amp; QUICK ACCESS</span>
            <h3>Recently Generated Summaries</h3>
          </div>
          <button class="btn btn-secondary btn-sm" data-nav="summarizer">Summarizer ↗</button>
        </div>
        <div class="list-stack" style="margin-bottom:14px;">
          ${
            recentSums.length
              ? recentSums
                  .map(
                    (s) => `
                  <div class="list-item">
                    <div>
                      <strong>${escapeHtml(s.title)}</strong>
                      <div class="muted">${escapeHtml(s.summary_type)} · ${escapeHtml(s.language.toUpperCase())}</div>
                    </div>
                    ${renderAiSourceBadge(s.ai_source)}
                  </div>`
                  )
                  .join("")
              : `<div class="muted">No summaries yet. Summarize any uploaded PDF or TXT note.</div>`
          }
        </div>
        <div class="quick-4-grid">
          <button type="button" class="btn btn-secondary btn-sm" data-nav="tutor">💬 AI Tutor</button>
          <button type="button" class="btn btn-secondary btn-sm" data-nav="vault">📁 Study Vault</button>
          <button type="button" class="btn btn-secondary btn-sm" data-nav="practice">⚡ Practice Arena</button>
          <button type="button" class="btn btn-secondary btn-sm" data-nav="planner">📅 Revision Planner</button>
        </div>
      </article>
    </section>
  `;

  container.querySelectorAll("[data-nav]").forEach((el) =>
    el.addEventListener("click", () => setView(el.dataset.nav))
  );
  container.querySelectorAll(".dash-weak-btn").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.testDefaultTopic = btn.dataset.topic;
      state.practiceTab = "quiz";
      setView("practice");
    })
  );
  container.querySelectorAll(".dash-open-mat").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.selectedMaterialId = Number(btn.dataset.id);
      setView("tutor");
    })
  );
  container.querySelectorAll(".dash-task-chk").forEach((chk) =>
    chk.addEventListener("change", async () => {
      const res = await api.togglePlannerTask(Number(chk.dataset.id), chk.checked);
      if (res.xp_awarded) showToast("Study task completed! +15 XP");
      renderDashboardView(container, { state, setView, refreshGlobalHeader });
    })
  );
  container.querySelectorAll(".dash-rev-chk").forEach((chk) =>
    chk.addEventListener("change", async () => {
      const res = await api.updateRevisionTask(Number(chk.dataset.id), { completed: chk.checked });
      if (res.xp_awarded) showToast("Revision task completed! +15 XP");
      renderDashboardView(container, { state, setView, refreshGlobalHeader });
    })
  );
}

export async function renderVaultView(container, { state, setView, refreshGlobalHeader }) {
  const res = await api.listFiles({
    subject: state.vaultSubject || "",
    q: state.vaultSearch || "",
  });
  const materials = res.materials || [];
  const subjects = res.subjects || [];
  const activeId = state.vaultPreviewId || materials[0]?.id || null;
  let previewDetail = null;
  if (activeId) {
    try {
      previewDetail = await api.getFile(activeId);
    } catch {
      previewDetail = null;
    }
  }

  container.innerHTML = `
    <div class="card" style="margin-bottom:18px;">
      <div class="card-header">
        <div>
          <h2>Smart Study Vault</h2>
          <p class="muted">Upload PDF or TXT study materials (max 10 MB). Extract page-referenced text for AI Tutor, Summarizer, Quizzes, and Flashcards.</p>
        </div>
      </div>
      <form id="vault-upload-form" class="vault-upload-grid">
        <label class="vault-dropzone" id="vault-dropzone">
          <input id="vault-file-input" type="file" accept=".pdf,.txt,application/pdf,text/plain" required />
          <span class="vault-drop-title">Drop a PDF or TXT file here, or click to choose</span>
          <small id="vault-file-chosen" class="muted">Supported: .pdf, .txt · Max size: 10 MB</small>
        </label>
        <div class="vault-meta-fields">
          <input id="vault-subject" type="text" placeholder="Subject (e.g. Physics, DBMS, Biology)" value="General" />
          <input id="vault-topic" type="text" placeholder="Topic (e.g. Thermodynamics, SQL Joins)" />
          <input id="vault-title" type="text" placeholder="Document Title (optional)" />
          <button id="vault-upload-btn" type="submit" class="btn btn-primary">Upload &amp; Extract</button>
        </div>
      </form>
      <div id="vault-upload-progress-wrap" class="hidden" style="margin-top:12px;">
        <div class="muted" id="vault-upload-status">Uploading...</div>
        <div class="progress-track"><div id="vault-upload-bar" class="progress-fill" style="width:0%"></div></div>
      </div>
      <div id="vault-upload-error" style="margin-top:10px;"></div>
    </div>

    <div class="card" style="margin-bottom:18px;">
      <form id="vault-filter-form" class="form-row" style="margin-top:0;">
        <input id="vault-search-input" type="search" value="${escapeHtml(state.vaultSearch || "")}" placeholder="Search notes by title, topic, or extracted content..." style="flex:2;min-width:200px;" />
        <select id="vault-subject-filter">
          <option value="">All Subjects</option>
          ${subjects.map((s) => `<option value="${escapeHtml(s)}" ${s === state.vaultSubject ? "selected" : ""}>${escapeHtml(s)}</option>`).join("")}
        </select>
        <button type="submit" class="btn btn-secondary">Filter</button>
      </form>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-header">
          <h3>Your Documents (${materials.length})</h3>
        </div>
        <div class="list-stack">
          ${
            materials.length
              ? materials
                  .map(
                    (m) => `
                  <div class="module-card ${m.id === previewDetail?.material?.id ? "active" : ""} vault-doc-item" data-id="${m.id}">
                    <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">
                      <div>
                        <strong>${escapeHtml(m.title)}</strong>
                        <div class="muted">${escapeHtml(m.subject)}${m.topic ? ` · ${escapeHtml(m.topic)}` : ""}</div>
                      </div>
                      <span class="badge ${m.processing_status === "ready" ? "badge-success" : "badge-warning"}">${escapeHtml(m.processing_status)}</span>
                    </div>
                    <div class="muted" style="font-size:12px;">
                      ${escapeHtml(m.file_type.toUpperCase())} · ${(m.file_size_bytes / 1024).toFixed(1)} KB · ${m.page_count} page(s) · ${m.word_count} words · ${escapeHtml(m.created_at)}
                    </div>
                  </div>
                `
                  )
                  .join("")
              : renderEmptyState({
                  icon: "📚",
                  title: "Study Vault is empty",
                  subtitle: "Upload your lecture PDFs or TXT notes above to unlock AI-grounded study tools.",
                })
          }
        </div>
      </div>

      <div class="card">
        ${
          previewDetail
            ? `
              <div class="card-header">
                <div>
                  <h3>${escapeHtml(previewDetail.material.title)}</h3>
                  <div class="muted">${escapeHtml(previewDetail.material.original_filename)} · ${previewDetail.material.chunk_count} indexed chunks</div>
                </div>
                <div style="display:flex;gap:6px;flex-wrap:wrap;">
                  <a class="btn btn-secondary btn-sm" href="/api/files/${previewDetail.material.id}/download">Download</a>
                  <button type="button" id="vault-del-btn" data-id="${previewDetail.material.id}" class="btn btn-sm btn-danger-soft">Delete</button>
                </div>
              </div>
              ${
                previewDetail.material.processing_status !== "ready"
                  ? `<div class="ai-error-box" style="margin-bottom:12px;"><strong>Extraction Notice:</strong> ${escapeHtml(previewDetail.material.processing_error)}</div>`
                  : `<div class="chip-row" style="margin-bottom:12px;">
                      <button type="button" class="btn btn-primary btn-sm vault-action-tutor" data-id="${previewDetail.material.id}">Ask AI Tutor</button>
                      <button type="button" class="btn btn-secondary btn-sm vault-action-summary" data-id="${previewDetail.material.id}">Summarize</button>
                      <button type="button" class="btn btn-secondary btn-sm vault-action-quiz" data-id="${previewDetail.material.id}" data-topic="${escapeHtml(previewDetail.material.topic || previewDetail.material.title)}">Practice Quiz</button>
                      <button type="button" class="btn btn-secondary btn-sm vault-action-fc" data-id="${previewDetail.material.id}">Flashcards</button>
                    </div>`
              }
              <div class="vault-text-preview">${escapeHtml(previewDetail.material.extracted_text || "No extracted text available.")}</div>
            `
            : `<div class="muted">Select a document to inspect extracted text and launch AI study actions.</div>`
        }
      </div>
    </div>
  `;

  const fileInput = container.querySelector("#vault-file-input");
  const chosenLabel = container.querySelector("#vault-file-chosen");
  fileInput?.addEventListener("change", () => {
    const f = fileInput.files?.[0];
    chosenLabel.textContent = f ? `${f.name} (${(f.size / 1024 / 1024).toFixed(2)} MB)` : "Supported: .pdf, .txt · Max size: 10 MB";
  });

  container.querySelector("#vault-upload-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = fileInput.files?.[0];
    if (!f) return;
    if (f.size > 10 * 1024 * 1024) {
      container.querySelector("#vault-upload-error").innerHTML = renderErrorBox(
        new Error("File exceeds the 10 MB maximum upload size.")
      );
      return;
    }

    const btn = container.querySelector("#vault-upload-btn");
    const progWrap = container.querySelector("#vault-upload-progress-wrap");
    const progBar = container.querySelector("#vault-upload-bar");
    const progStatus = container.querySelector("#vault-upload-status");
    const errBox = container.querySelector("#vault-upload-error");

    btn.disabled = true;
    errBox.innerHTML = "";
    progWrap.classList.remove("hidden");
    progBar.style.width = "0%";
    progStatus.textContent = "Uploading...";

    const fd = new FormData();
    fd.append("file", f);
    fd.append("subject", container.querySelector("#vault-subject").value.trim() || "General");
    fd.append("topic", container.querySelector("#vault-topic").value.trim());
    fd.append("title", container.querySelector("#vault-title").value.trim());

    try {
      const uploaded = await api.uploadFile(fd, (pct) => {
        progBar.style.width = `${pct}%`;
        progStatus.textContent = pct < 100 ? `Uploading... ${pct}%` : "Extracting and indexing text...";
      });
      state.vaultPreviewId = uploaded.material.id;
      showToast(`Uploaded "${uploaded.material.title}" (${uploaded.material.processing_status})`);
      await refreshGlobalHeader();
      renderVaultView(container, { state, setView, refreshGlobalHeader });
    } catch (err) {
      btn.disabled = false;
      progWrap.classList.add("hidden");
      errBox.innerHTML = renderErrorBox(err);
    }
  });

  container.querySelector("#vault-filter-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    state.vaultSearch = container.querySelector("#vault-search-input").value.trim();
    state.vaultSubject = container.querySelector("#vault-subject-filter").value;
    renderVaultView(container, { state, setView, refreshGlobalHeader });
  });

  container.querySelectorAll(".vault-doc-item").forEach((el) =>
    el.addEventListener("click", () => {
      state.vaultPreviewId = Number(el.dataset.id);
      renderVaultView(container, { state, setView, refreshGlobalHeader });
    })
  );

  container.querySelector("#vault-del-btn")?.addEventListener("click", async (e) => {
    const id = Number(e.currentTarget.dataset.id);
    await api.deleteFile(id);
    if (state.vaultPreviewId === id) state.vaultPreviewId = null;
    showToast("Document deleted from Study Vault.");
    await refreshGlobalHeader();
    renderVaultView(container, { state, setView, refreshGlobalHeader });
  });

  container.querySelector(".vault-action-tutor")?.addEventListener("click", (e) => {
    state.selectedMaterialId = Number(e.currentTarget.dataset.id);
    state.activeConversationId = null;
    state.tutorTab = "ask";
    setView("tutor");
  });
  container.querySelector(".vault-action-summary")?.addEventListener("click", (e) => {
    state.selectedMaterialId = Number(e.currentTarget.dataset.id);
    setView("summarizer");
  });
  container.querySelector(".vault-action-quiz")?.addEventListener("click", (e) => {
    state.selectedMaterialId = Number(e.currentTarget.dataset.id);
    state.testDefaultTopic = e.currentTarget.dataset.topic;
    state.practiceTab = "quiz";
    setView("practice");
  });
  container.querySelector(".vault-action-fc")?.addEventListener("click", (e) => {
    state.selectedMaterialId = Number(e.currentTarget.dataset.id);
    setView("flashcards");
  });
}

export async function renderTutorView(container, { state, refreshGlobalHeader }) {
  const tab = state.tutorTab || "ask";
  const [filesRes, convsRes, plansRes] = await Promise.all([
    api.listFiles(),
    api.listConversations(),
    api.listPlans(),
  ]);
  const materials = (filesRes.materials || []).filter((m) => m.processing_status === "ready");
  const conversations = convsRes.conversations || [];

  let activeConv = null;
  let messages = [];
  if (state.activeConversationId) {
    try {
      const detail = await api.getConversation(state.activeConversationId);
      activeConv = detail.conversation;
      messages = detail.messages || [];
    } catch {
      state.activeConversationId = null;
    }
  }

  const defaultLang = state.progressData?.student?.preferred_language || "en";

  container.innerHTML = `
    <div class="filter-bar">
      <div class="pill-group">
        <button type="button" class="pill-btn ${tab === "ask" ? "active" : ""}" data-tutor-tab="ask">Document &amp; Topic Tutor</button>
        <button type="button" class="pill-btn ${tab === "plans" ? "active" : ""}" data-tutor-tab="plans">Learning Plans (${(plansRes.plans || []).length})</button>
      </div>
    </div>
    <div id="tutor-tab-body"></div>
  `;

  container.querySelectorAll("[data-tutor-tab]").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.tutorTab = btn.dataset.tutorTab;
      renderTutorView(container, { state, refreshGlobalHeader });
    })
  );

  const body = container.querySelector("#tutor-tab-body");
  if (tab === "plans") {
    await renderLearningPlansTab(body, { state, plans: plansRes.plans || [], refreshGlobalHeader, reRender: () => renderTutorView(container, { state, refreshGlobalHeader }) });
    return;
  }

  const selectedMatId = activeConv?.material_id ?? state.selectedMaterialId ?? "";

  body.innerHTML = `
    <div class="tutor-layout">
      <div class="card">
        <div class="card-header">
          <h3>Conversations</h3>
          <button type="button" id="tutor-new-chat" class="btn btn-primary btn-sm">+ New</button>
        </div>
        <div class="list-stack">
          ${
            conversations.length
              ? conversations
                  .map(
                    (c) => `
                  <div class="module-card ${c.id === activeConv?.id ? "active" : ""} tutor-conv-item" data-id="${c.id}">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                      <strong>${escapeHtml(c.title)}</strong>
                      <button type="button" class="btn btn-secondary btn-sm tutor-del-conv" data-id="${c.id}" title="Delete">✕</button>
                    </div>
                    <div class="muted" style="font-size:12px;">${c.material_title ? `📄 ${escapeHtml(c.material_title)}` : escapeHtml(c.topic || c.subject || "General")} · ${escapeHtml(c.language.toUpperCase())}</div>
                  </div>
                `
                  )
                  .join("")
              : `<div class="muted">No saved chats yet. Ask a question to start.</div>`
          }
        </div>
      </div>

      <div class="card">
        <div class="tutor-controls-grid">
          <select id="tutor-material-select">
            <option value="">General Educational Topic (No Document)</option>
            ${materials
              .map(
                (m) => `<option value="${m.id}" ${Number(selectedMatId) === m.id ? "selected" : ""}>📄 ${escapeHtml(m.title)} (${escapeHtml(m.subject)})</option>`
              )
              .join("")}
          </select>
          <select id="tutor-mode-select">
            <option value="simple">Explain Simply</option>
            <option value="step_by_step">Step by Step</option>
            <option value="real_world">Real-World Example</option>
            <option value="beginner">Explain Like I'm a Beginner</option>
            <option value="exam_oriented">Exam-Oriented Answer</option>
          </select>
          <select id="tutor-lang-select">
            <option value="en" ${defaultLang === "en" ? "selected" : ""}>English</option>
            <option value="hi" ${defaultLang === "hi" ? "selected" : ""}>Hindi (हिन्दी)</option>
          </select>
          <input id="tutor-topic-input" type="text" value="${escapeHtml(activeConv?.topic || state.tutorPrefillTopic || "")}" placeholder="Topic (optional if document selected)" />
        </div>

        <div id="tutor-messages-box" class="chat-box" style="height:360px;margin:14px 0;">
          ${
            messages.length
              ? messages
                  .map((m) => {
                    const cites = m.citations || [];
                    const followUps = m.follow_ups || [];
                    return `
                      <div class="chat-msg ${m.role === "user" ? "user" : "assistant"}">
                        <div style="white-space:pre-wrap;">${escapeHtml(m.content)}</div>
                        ${
                          m.role === "assistant"
                            ? `<div class="tutor-msg-meta">
                                ${renderAiSourceBadge(m.ai_source)}
                                <span class="badge badge-purple">${escapeHtml((m.grounding_type || "general").replaceAll("_", " "))}</span>
                              </div>
                              ${
                                cites.length
                                  ? `<div class="tutor-citations">${cites
                                      .map((c) => `<span class="citation-pill">📄 ${escapeHtml(c.title || "Notes")} · Page ${c.page_number ?? 1}</span>`)
                                      .join("")}</div>`
                                  : ""
                              }
                              ${
                                followUps.length
                                  ? `<div class="tutor-followups">${followUps
                                      .map((q) => `<button type="button" class="btn btn-secondary btn-sm tutor-followup-btn" data-q="${escapeHtml(q)}">${escapeHtml(q)}</button>`)
                                      .join("")}</div>`
                                  : ""
                              }`
                            : ""
                        }
                      </div>
                    `;
                  })
                  .join("")
              : `<div class="muted">Select a document from Study Vault or type any topic question below.</div>`
          }
        </div>

        <div id="tutor-error-slot"></div>
        <form id="tutor-ask-form" class="form-row" style="margin-top:0;">
          <input id="tutor-question-input" type="text" placeholder="Ask your AI Personal Tutor..." required style="flex:1;" />
          <button id="tutor-send-btn" type="submit" class="btn btn-primary">Ask Tutor</button>
        </form>
      </div>
    </div>
  `;

  const box = body.querySelector("#tutor-messages-box");
  if (box) box.scrollTop = box.scrollHeight;

  const sendQuestion = async (questionText, allowOffline = false) => {
    const btn = body.querySelector("#tutor-send-btn");
    const errSlot = body.querySelector("#tutor-error-slot");
    errSlot.innerHTML = "";
    btn.disabled = true;
    btn.textContent = "Thinking...";

    const matVal = body.querySelector("#tutor-material-select").value;
    try {
      const res = await api.askTutor({
        conversation_id: activeConv?.id ?? null,
        material_id: matVal ? Number(matVal) : null,
        topic: body.querySelector("#tutor-topic-input").value.trim(),
        message: questionText,
        explanation_mode: body.querySelector("#tutor-mode-select").value,
        language: body.querySelector("#tutor-lang-select").value,
        allow_offline_fallback: allowOffline,
      });
      state.activeConversationId = res.conversation.id;
      state.tutorPrefillTopic = "";
      renderTutorView(container, { state, refreshGlobalHeader });
    } catch (err) {
      btn.disabled = false;
      btn.textContent = "Ask Tutor";
      errSlot.innerHTML = renderErrorBox(err, {
        retryId: "tutor-retry-btn",
        offlineId: "tutor-offline-btn",
      });
      errSlot.querySelector("#tutor-retry-btn")?.addEventListener("click", () => sendQuestion(questionText, false));
      errSlot.querySelector("#tutor-offline-btn")?.addEventListener("click", () => sendQuestion(questionText, true));
    }
  };

  body.querySelector("#tutor-new-chat")?.addEventListener("click", () => {
    state.activeConversationId = null;
    renderTutorView(container, { state, refreshGlobalHeader });
  });
  body.querySelectorAll(".tutor-conv-item").forEach((el) =>
    el.addEventListener("click", (e) => {
      if (e.target.closest(".tutor-del-conv")) return;
      state.activeConversationId = Number(el.dataset.id);
      renderTutorView(container, { state, refreshGlobalHeader });
    })
  );
  body.querySelectorAll(".tutor-del-conv").forEach((btn) =>
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const id = Number(btn.dataset.id);
      await api.deleteConversation(id);
      if (state.activeConversationId === id) state.activeConversationId = null;
      renderTutorView(container, { state, refreshGlobalHeader });
    })
  );
  body.querySelectorAll(".tutor-followup-btn").forEach((btn) =>
    btn.addEventListener("click", () => sendQuestion(btn.dataset.q))
  );
  body.querySelector("#tutor-ask-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const input = body.querySelector("#tutor-question-input");
    const q = input.value.trim();
    if (!q) return;
    sendQuestion(q);
  });
}

async function renderLearningPlansTab(container, { state, plans, refreshGlobalHeader, reRender }) {
  const activePlan = plans.find((p) => p.id === state.activePlanId) || plans[0];
  state.activePlanId = activePlan?.id ?? null;

  let detail = null;
  let modules = [];
  let activeMod = null;
  if (activePlan) {
    detail = await api.getPlanDetail(activePlan.id);
    modules = detail.plan.modules;
    activeMod = modules.find((m) => m.id === state.activeModuleId) || modules[0];
    state.activeModuleId = activeMod?.id ?? null;
  }

  container.innerHTML = `
    <div class="card" style="margin-bottom:16px;">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
        <div>
          <strong>Learning Plan:</strong>
          ${
            plans.length
              ? `<select id="plan-selector" style="margin-left:8px;">
                  ${plans.map((p) => `<option value="${p.id}" ${p.id === activePlan.id ? "selected" : ""}>${escapeHtml(p.topic)} (${escapeHtml(p.level)})</option>`).join("")}
                </select>`
              : `<span class="muted">None yet</span>`
          }
        </div>
        <div style="display:flex;align-items:center;gap:10px;">
          ${activePlan ? `<span class="badge badge-purple">${modules.filter((m) => m.completed).length} / ${modules.length} modules done</span>` : ""}
          <button id="toggle-create-plan" class="btn btn-primary btn-sm">+ New Learning Plan</button>
        </div>
      </div>
      ${
        state.showCreatePlanForm || !plans.length
          ? `
        <form id="create-plan-form" class="form-row" style="margin-top:14px;padding-top:14px;border-top:1px solid var(--border);">
          <input id="plan-topic" type="text" placeholder="Topic (e.g. Data Structures, Algebra)" required style="flex:2;min-width:200px;" />
          <select id="plan-level">
            <option value="Beginner">Beginner</option>
            <option value="Intermediate">Intermediate</option>
            <option value="Advanced">Advanced</option>
          </select>
          <input id="plan-goal" type="text" placeholder="Goal (optional)" style="flex:2;min-width:180px;" />
          <button type="submit" class="btn btn-primary">Generate Plan</button>
        </form>
        <div id="create-plan-error"></div>
      `
          : ""
      }
    </div>

    ${
      activePlan
        ? `
      <div class="grid-2">
        <div class="card">
          <h3>Modules</h3>
          <div class="list-stack">
            ${modules
              .map(
                (m) => `
              <div class="module-card ${m.id === activeMod?.id ? "active" : ""}" data-mod-id="${m.id}">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                  <strong>${escapeHtml(m.title)}</strong>
                  <input type="checkbox" class="mod-check" data-mod-id="${m.id}" ${m.completed ? "checked" : ""} title="Mark Complete (+25 XP)" />
                </div>
                <div class="muted">${escapeHtml(m.summary)}</div>
              </div>`
              )
              .join("")}
          </div>
        </div>
        <div class="list-stack">
          ${
            activeMod
              ? `
            <div class="card">
              <div class="card-header">
                <h3>${escapeHtml(activeMod.title)}</h3>
                <span class="badge badge-purple">${escapeHtml(activeMod.topic_tag)}</span>
              </div>
              <p style="margin:10px 0;">${escapeHtml(activeMod.content)}</p>
              <button id="take-mod-quiz-btn" class="btn btn-primary btn-sm">Take Module Test</button>
            </div>
            <div id="module-quiz-slot"></div>
          `
              : ""
          }
          <div class="card">
            <h3>Module Chat</h3>
            <div class="chat-box">
              ${
                detail.messages.length === 0
                  ? `<div class="muted">Ask anything about ${escapeHtml(activePlan.topic)}...</div>`
                  : detail.messages
                      .map((msg) => `<div class="chat-msg ${msg.role === "user" ? "user" : "assistant"}">${escapeHtml(msg.content)}</div>`)
                      .join("")
              }
            </div>
            <div id="plan-chat-error"></div>
            <form id="plan-tutor-form" class="form-row" style="margin-top:0;">
              <input id="plan-tutor-input" type="text" placeholder="Ask a question..." required style="flex:1;" />
              <button type="submit" class="btn btn-primary">Send</button>
            </form>
          </div>
        </div>
      </div>`
        : ""
    }
  `;

  container.querySelector("#toggle-create-plan")?.addEventListener("click", () => {
    state.showCreatePlanForm = !state.showCreatePlanForm;
    reRender();
  });

  const submitPlan = async (allowOffline = false) => {
    const topic = container.querySelector("#plan-topic").value.trim();
    const level = container.querySelector("#plan-level").value;
    const goal = container.querySelector("#plan-goal").value.trim();
    try {
      const res = await api.createPlan({ topic, level, goal, allow_offline_fallback: allowOffline });
      state.activePlanId = res.plan.id;
      state.activeModuleId = res.plan.modules[0]?.id ?? null;
      state.showCreatePlanForm = false;
      showToast(`Created plan "${res.plan.topic}"!`);
      await refreshGlobalHeader();
      reRender();
    } catch (err) {
      const slot = container.querySelector("#create-plan-error");
      slot.innerHTML = renderErrorBox(err, { offlineId: "plan-offline-btn" });
      slot.querySelector("#plan-offline-btn")?.addEventListener("click", () => submitPlan(true));
    }
  };
  container.querySelector("#create-plan-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    submitPlan(false);
  });

  if (!activePlan) return;
  container.querySelector("#plan-selector")?.addEventListener("change", (e) => {
    state.activePlanId = Number(e.target.value);
    state.activeModuleId = null;
    reRender();
  });
  container.querySelectorAll(".module-card").forEach((el) =>
    el.addEventListener("click", (e) => {
      if (e.target.classList.contains("mod-check")) return;
      state.activeModuleId = Number(el.dataset.modId);
      reRender();
    })
  );
  container.querySelectorAll(".mod-check").forEach((chk) =>
    chk.addEventListener("change", async () => {
      const res = await api.toggleModule(Number(chk.dataset.modId), chk.checked);
      if (res.xp_awarded) showToast("Lesson completed! +25 XP earned.");
      await refreshGlobalHeader();
      reRender();
    })
  );
  container.querySelector("#take-mod-quiz-btn")?.addEventListener("click", () => {
    mountQuizRunner({
      container: container.querySelector("#module-quiz-slot"),
      topicTag: activeMod.topic_tag,
      level: activePlan.level,
      mode: "lesson_quiz",
      planId: activePlan.id,
      moduleId: activeMod.id,
      onComplete: refreshGlobalHeader,
    });
  });

  const sendPlanChat = async (message, allowOffline = false) => {
    try {
      await api.sendTutorMessage({
        plan_id: activePlan.id,
        module_id: activeMod?.id ?? null,
        message,
        allow_offline_fallback: allowOffline,
      });
      reRender();
    } catch (err) {
      const slot = container.querySelector("#plan-chat-error");
      slot.innerHTML = renderErrorBox(err, { offlineId: "plan-chat-offline-btn" });
      slot.querySelector("#plan-chat-offline-btn")?.addEventListener("click", () => sendPlanChat(message, true));
    }
  };
  container.querySelector("#plan-tutor-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const msg = container.querySelector("#plan-tutor-input").value.trim();
    if (msg) sendPlanChat(msg);
  });
}

export async function renderSummarizerView(container, { state, refreshGlobalHeader }) {
  const [filesRes, sumsRes] = await Promise.all([api.listFiles(), api.listSummaries()]);
  const readyDocs = (filesRes.materials || []).filter((m) => m.processing_status === "ready");
  const summaries = sumsRes.summaries || [];
  const activeSummary = summaries.find((s) => s.id === state.activeSummaryId) || summaries[0] || null;
  const defaultLang = state.progressData?.student?.preferred_language || "en";

  container.innerHTML = `
    <div class="card" style="margin-bottom:18px;">
      <h2>AI Summarizer</h2>
      <p class="muted">Generate structured short, detailed, chapter-wise, and exam-oriented summaries directly from your uploaded documents.</p>
      <form id="summary-gen-form" class="form-row">
        <select id="sum-doc-select" required style="flex:2;min-width:220px;">
          ${
            readyDocs.length
              ? readyDocs
                  .map(
                    (d) => `<option value="${d.id}" ${Number(state.selectedMaterialId) === d.id ? "selected" : ""}>${escapeHtml(d.title)} (${escapeHtml(d.subject)})</option>`
                  )
                  .join("")
              : `<option value="">Upload a PDF or TXT in Study Vault first</option>`
          }
        </select>
        <select id="sum-type-select">
          <option value="detailed">Detailed Summary</option>
          <option value="short">Short Summary</option>
          <option value="chapter_wise">Chapter-wise Breakdown</option>
          <option value="exam_notes">Exam Revision Notes</option>
          <option value="full">Full Study Guide</option>
        </select>
        <select id="sum-lang-select">
          <option value="en" ${defaultLang === "en" ? "selected" : ""}>English</option>
          <option value="hi" ${defaultLang === "hi" ? "selected" : ""}>Hindi (हिन्दी)</option>
        </select>
        <button id="sum-gen-btn" type="submit" class="btn btn-primary" ${readyDocs.length ? "" : "disabled"}>Generate Summary</button>
      </form>
      <div id="sum-error-slot"></div>
    </div>

    <div class="grid-2">
      <div class="card">
        <h3>Saved Summaries (${summaries.length})</h3>
        <div class="list-stack" style="margin-top:10px;">
          ${
            summaries.length
              ? summaries
                  .map(
                    (s) => `
                  <div class="module-card ${s.id === activeSummary?.id ? "active" : ""} sum-list-item" data-id="${s.id}">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                      <strong>${escapeHtml(s.title)}</strong>
                      ${renderAiSourceBadge(s.ai_source)}
                    </div>
                    <div class="muted">${escapeHtml(s.summary_type)} · ${escapeHtml(s.language.toUpperCase())} · ${escapeHtml(s.created_at)}</div>
                  </div>
                `
                  )
                  .join("")
              : renderEmptyState({
                  icon: "📝",
                  title: "No summaries generated yet",
                  subtitle: "Pick an uploaded document above to create your first structured summary.",
                })
          }
        </div>
      </div>

      <div class="card">
        ${
          activeSummary
            ? `
              <div class="card-header">
                <div>
                  <h3>${escapeHtml(activeSummary.title)}</h3>
                  <div class="muted">${escapeHtml(activeSummary.summary_type)} · ${escapeHtml(activeSummary.language.toUpperCase())}</div>
                </div>
                <div style="display:flex;gap:6px;flex-wrap:wrap;">
                  <button type="button" id="sum-regen-btn" data-id="${activeSummary.id}" class="btn btn-secondary btn-sm">Regenerate</button>
                  <a class="btn btn-secondary btn-sm" href="/api/summaries/${activeSummary.id}/download">Download .md</a>
                  <button type="button" id="sum-del-btn" data-id="${activeSummary.id}" class="btn btn-sm btn-danger-soft">Delete</button>
                </div>
              </div>
              <div class="summary-sections">
                <section><h4>Short Summary</h4><p>${escapeHtml(activeSummary.short_summary)}</p></section>
                <section><h4>Detailed Summary</h4><p style="white-space:pre-wrap;">${escapeHtml(activeSummary.detailed_summary)}</p></section>
                ${
                  activeSummary.chapter_summaries?.length
                    ? `<section><h4>Chapter-wise Breakdown</h4>${activeSummary.chapter_summaries
                        .map((c) => `<div class="list-item" style="flex-direction:column;align-items:flex-start;"><strong>${escapeHtml(c.chapter || "Section")}</strong><div class="muted">${escapeHtml(c.summary || "")}</div></div>`)
                        .join("")}</section>`
                    : ""
                }
                ${
                  activeSummary.definitions?.length
                    ? `<section><h4>Important Definitions</h4><ul>${activeSummary.definitions.map((d) => `<li>${escapeHtml(d)}</li>`).join("")}</ul></section>`
                    : ""
                }
                ${
                  activeSummary.key_points?.length
                    ? `<section><h4>Key Points</h4><ul>${activeSummary.key_points.map((k) => `<li>${escapeHtml(k)}</li>`).join("")}</ul></section>`
                    : ""
                }
                ${
                  activeSummary.formulas?.length
                    ? `<section><h4>Important Formulas</h4><ul>${activeSummary.formulas.map((f) => `<li><code>${escapeHtml(f)}</code></li>`).join("")}</ul></section>`
                    : ""
                }
                ${
                  activeSummary.exam_notes?.length
                    ? `<section><h4>Exam Revision Notes</h4><ul>${activeSummary.exam_notes.map((n) => `<li>${escapeHtml(n)}</li>`).join("")}</ul></section>`
                    : ""
                }
              </div>
            `
            : `<div class="muted">Select a summary to read, regenerate, or download.</div>`
        }
      </div>
    </div>
  `;

  const generate = async (allowOffline = false) => {
    const docId = Number(container.querySelector("#sum-doc-select").value);
    if (!docId) return;
    const btn = container.querySelector("#sum-gen-btn");
    const errSlot = container.querySelector("#sum-error-slot");
    errSlot.innerHTML = "";
    btn.disabled = true;
    btn.textContent = "Summarizing...";
    try {
      const res = await api.generateSummary({
        material_id: docId,
        summary_type: container.querySelector("#sum-type-select").value,
        language: container.querySelector("#sum-lang-select").value,
        allow_offline_fallback: allowOffline,
      });
      state.activeSummaryId = res.summary.id;
      showToast("Summary generated!");
      await refreshGlobalHeader();
      renderSummarizerView(container, { state, refreshGlobalHeader });
    } catch (err) {
      btn.disabled = false;
      btn.textContent = "Generate Summary";
      errSlot.innerHTML = renderErrorBox(err, {
        retryId: "sum-retry-btn",
        offlineId: "sum-offline-btn",
      });
      errSlot.querySelector("#sum-retry-btn")?.addEventListener("click", () => generate(false));
      errSlot.querySelector("#sum-offline-btn")?.addEventListener("click", () => generate(true));
    }
  };

  container.querySelector("#summary-gen-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    generate(false);
  });
  container.querySelectorAll(".sum-list-item").forEach((el) =>
    el.addEventListener("click", () => {
      state.activeSummaryId = Number(el.dataset.id);
      renderSummarizerView(container, { state, refreshGlobalHeader });
    })
  );
  container.querySelector("#sum-regen-btn")?.addEventListener("click", async (e) => {
    const id = Number(e.currentTarget.dataset.id);
    e.currentTarget.disabled = true;
    e.currentTarget.textContent = "Regenerating...";
    try {
      await api.regenerateSummary(id);
      showToast("Summary regenerated!");
      renderSummarizerView(container, { state, refreshGlobalHeader });
    } catch (err) {
      e.currentTarget.disabled = false;
      e.currentTarget.textContent = "Regenerate";
      container.querySelector("#sum-error-slot").innerHTML = renderErrorBox(err);
    }
  });
  container.querySelector("#sum-del-btn")?.addEventListener("click", async (e) => {
    const id = Number(e.currentTarget.dataset.id);
    await api.deleteSummary(id);
    if (state.activeSummaryId === id) state.activeSummaryId = null;
    showToast("Summary deleted.");
    await refreshGlobalHeader();
    renderSummarizerView(container, { state, refreshGlobalHeader });
  });
}
