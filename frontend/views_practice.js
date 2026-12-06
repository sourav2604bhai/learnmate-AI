import { api } from "./api.js";
import {
  escapeHtml,
  mountQuizRunner,
  renderAiSourceBadge,
  renderEmptyState,
  renderErrorBox,
  renderStatCard,
  showToast,
} from "./components.js";
import { cleanupExamRoomResources, renderExamRoomsView } from "./views_exam_rooms.js";

export async function renderPracticeArenaView(
  container,
  { state, setView, refreshGlobalHeader, renderArenaMultiplayer }
) {
  const tab = state.practiceTab || "quiz";

  container.innerHTML = `
    <div class="filter-bar">
      <div class="pill-group">
        <button type="button" class="pill-btn ${tab === "quiz" ? "active" : ""}" data-prac-tab="quiz">AI Practice Quiz</button>
        <button type="button" class="pill-btn ${tab === "multiplayer" ? "active" : ""}" data-prac-tab="multiplayer">Multiplayer Arena</button>
        <button type="button" class="pill-btn ${tab === "exam_rooms" ? "active" : ""}" data-prac-tab="exam_rooms">Exam Rooms</button>
        <button type="button" class="pill-btn ${tab === "history" ? "active" : ""}" data-prac-tab="history">Quiz History</button>
      </div>
    </div>
    <div id="practice-tab-body"></div>
  `;

  container.querySelectorAll("[data-prac-tab]").forEach((btn) =>
    btn.addEventListener("click", () => {
      cleanupExamRoomResources();
      state.practiceTab = btn.dataset.pracTab;
      renderPracticeArenaView(container, { state, setView, refreshGlobalHeader, renderArenaMultiplayer });
    })
  );

  const body = container.querySelector("#practice-tab-body");
  if (tab === "exam_rooms") {
    await renderExamRoomsView(body, { state });
    return;
  }
  if (tab === "multiplayer") {
    await renderArenaMultiplayer(body);
    return;
  }

  if (tab === "history") {
    const res = await api.getQuizHistory();
    const history = res.history || [];
    body.innerHTML = `
      <div class="card">
        <h3>Quiz &amp; Arena History (${history.length})</h3>
        ${
          history.length
            ? `<div class="table-wrap" style="margin-top:12px;">
                <table>
                  <thead>
                    <tr><th>Topic</th><th>Mode</th><th>Score</th><th>Accuracy</th><th>XP</th><th>Source</th><th>Date</th></tr>
                  </thead>
                  <tbody>
                    ${history
                      .map(
                        (h) => `
                        <tr>
                          <td><strong>${escapeHtml(h.topic_tag)}</strong></td>
                          <td>${escapeHtml(h.mode)}</td>
                          <td>${h.score} / ${h.total}</td>
                          <td><span class="badge ${h.accuracy >= 70 ? "badge-success" : "badge-warning"}">${h.accuracy}%</span></td>
                          <td>+${h.xp_earned} XP</td>
                          <td>${renderAiSourceBadge(h.ai_source)}</td>
                          <td class="muted">${escapeHtml(h.created_at)}</td>
                        </tr>`
                      )
                      .join("")}
                  </tbody>
                </table>
              </div>`
            : renderEmptyState({
                icon: "✓",
                title: "No quiz history yet",
                subtitle: "Complete a practice quiz or multiplayer room to see your performance log.",
              })
        }
      </div>
    `;
    return;
  }

  const [weakData, filesRes, plansData, activeProctorRes] = await Promise.all([
    api.getWeakTopics(),
    api.listFiles(),
    api.listPlans(),
    api.getActiveProctorSession().catch(() => ({ session: null, quiz: null })),
  ]);
  const readyDocs = (filesRes.materials || []).filter((m) => m.processing_status === "ready");
  const defaultTopic =
    state.testDefaultTopic ||
    weakData.weak_topics[0]?.topic_tag ||
    plansData.plans[0]?.topic ||
    "Python Fundamentals";
  const defaultLang = state.progressData?.student?.preferred_language || "en";

  body.innerHTML = `
    <div class="card" style="margin-bottom:18px;">
      <h2>Practice Arena — AI Quiz Generator</h2>
      <p class="muted">Generate MCQs, short-answer, or descriptive questions from uploaded notes or any topic. Answers are graded securely on the server.</p>
      ${
        weakData.weak_topics.length
          ? `<div class="chip-row" style="margin:10px 0;">
              <span class="muted">Weak topic focus:</span>
              ${weakData.weak_topics
                .map((w) => `<button type="button" class="btn btn-secondary btn-sm quick-test-topic" data-topic="${escapeHtml(w.topic_tag)}">${escapeHtml(w.topic_tag)} (${w.avg_accuracy}%)</button>`)
                .join("")}
            </div>`
          : ""
      }
      <form id="practice-quiz-form" class="practice-form-grid">
        <select id="prac-material">
          <option value="">Topic-based Quiz (No Document)</option>
          ${readyDocs
            .map(
              (d) => `<option value="${d.id}" ${Number(state.selectedMaterialId) === d.id ? "selected" : ""}>📄 ${escapeHtml(d.title)} (${escapeHtml(d.subject)})</option>`
            )
            .join("")}
        </select>
        <input id="prac-topic" type="text" value="${escapeHtml(defaultTopic)}" placeholder="Topic or chapter" required />
        <select id="prac-level">
          <option value="Beginner">Beginner</option>
          <option value="Intermediate">Intermediate</option>
          <option value="Advanced">Advanced</option>
        </select>
        <select id="prac-qtype">
          <option value="mcq">Multiple Choice (MCQ)</option>
          <option value="short_answer">Short Answer</option>
          <option value="descriptive">Descriptive</option>
          <option value="mixed">Mixed Format</option>
        </select>
        <select id="prac-count">
          <option value="3">3 Questions</option>
          <option value="5" selected>5 Questions</option>
          <option value="8">8 Questions</option>
        </select>
        <select id="prac-timer">
          <option value="0">Untimed</option>
          <option value="180">3 Minutes</option>
          <option value="300">5 Minutes</option>
          <option value="600">10 Minutes</option>
        </select>
        <select id="prac-lang">
          <option value="en" ${defaultLang === "en" ? "selected" : ""}>English</option>
          <option value="hi" ${defaultLang === "hi" ? "selected" : ""}>Hindi (हिन्दी)</option>
        </select>
        <label class="proctor-toggle-pill">
          <input id="prac-proctored" type="checkbox" checked />
          <span>AI Live Proctored Mode (Webcam)</span>
        </label>
        <button type="submit" class="btn btn-primary">Start Practice Quiz</button>
      </form>
    </div>
    <div id="practice-quiz-slot"></div>
  `;

  body.querySelectorAll(".quick-test-topic").forEach((btn) =>
    btn.addEventListener("click", () => {
      body.querySelector("#prac-topic").value = btn.dataset.topic;
    })
  );

  body.querySelector("#practice-quiz-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const matVal = body.querySelector("#prac-material").value;
    await mountQuizRunner({
      container: body.querySelector("#practice-quiz-slot"),
      topicTag: body.querySelector("#prac-topic").value.trim(),
      materialId: matVal ? Number(matVal) : null,
      level: body.querySelector("#prac-level").value,
      questionType: body.querySelector("#prac-qtype").value,
      count: Number(body.querySelector("#prac-count").value) || 5,
      timeLimitSeconds: Number(body.querySelector("#prac-timer").value) || 0,
      language: body.querySelector("#prac-lang").value,
      mode: "practice",
      proctored: Boolean(body.querySelector("#prac-proctored")?.checked),
      onComplete: refreshGlobalHeader,
    });
  });

  if (activeProctorRes?.session && activeProctorRes?.quiz) {
    await mountQuizRunner({
      container: body.querySelector("#practice-quiz-slot"),
      topicTag: activeProctorRes.quiz.topic_tag,
      level: activeProctorRes.quiz.difficulty,
      questionType: activeProctorRes.quiz.question_type,
      timeLimitSeconds: activeProctorRes.quiz.time_limit_seconds,
      mode: activeProctorRes.quiz.mode || "practice",
      proctored: true,
      resumeQuiz: activeProctorRes.quiz,
      resumeProctorSession: activeProctorRes.session,
      onComplete: refreshGlobalHeader,
    });
  }
}

export async function renderRevisionPlannerView(container, { state, setView, refreshGlobalHeader }) {
  const [revRes, quickRes] = await Promise.all([api.listRevisionPlans(), api.getPlannerTasks()]);
  const revPlans = revRes.revision_plans || [];
  const activePlan = revPlans.find((p) => p.id === state.activeRevisionPlanId) || revPlans[0] || null;
  const tasks = activePlan ? activePlan.tasks || [] : revRes.revision_tasks || [];
  const defaultLang = state.progressData?.student?.preferred_language || "en";
  const defaultExamDate = new Date(Date.now() + 7 * 86400000).toISOString().slice(0, 10);

  // Build weekly calendar dates starting today
  const today = new Date();
  const weekDays = Array.from({ length: 7 }, (_, i) => {
    const d = new Date(today.getTime() + i * 86400000);
    return d.toISOString().slice(0, 10);
  });

  container.innerHTML = `
    <div class="card" style="margin-bottom:18px;">
      <div class="card-header">
        <div>
          <h2>AI Revision Planner</h2>
          <p class="muted">Generate a realistic, capacity-checked revision schedule based on your exam date, daily available hours, and topic difficulty.</p>
        </div>
      </div>
      <form id="rev-plan-form" class="rev-form-grid">
        <input id="rev-title" type="text" value="Final Exam Revision" placeholder="Plan Title" required />
        <input id="rev-exam-date" type="date" value="${defaultExamDate}" required />
        <input id="rev-daily-hours" type="number" min="0.5" max="12" step="0.5" value="2.5" title="Daily available hours" placeholder="Hours/day" required />
        <select id="rev-session-min" title="Preferred session duration">
          <option value="30">30 min sessions</option>
          <option value="45" selected>45 min sessions</option>
          <option value="60">60 min sessions</option>
          <option value="90">90 min sessions</option>
        </select>
        <input id="rev-subject" type="text" placeholder="Subject (e.g. Data Structures)" required />
        <input id="rev-chapters" type="text" placeholder="Chapters comma-separated (e.g. Trees, Graphs, DP)" required />
        <select id="rev-difficulty">
          <option value="medium">Medium Difficulty</option>
          <option value="hard">Hard Difficulty</option>
          <option value="easy">Easy Difficulty</option>
        </select>
        <input id="rev-completed" type="text" placeholder="Already completed (comma-separated, optional)" />
        <select id="rev-lang">
          <option value="en" ${defaultLang === "en" ? "selected" : ""}>English</option>
          <option value="hi" ${defaultLang === "hi" ? "selected" : ""}>Hindi (हिन्दी)</option>
        </select>
        <button id="rev-gen-btn" type="submit" class="btn btn-primary">Generate AI Schedule</button>
      </form>
      <div id="rev-error-slot"></div>
    </div>

    ${
      activePlan
        ? `
      <div class="card" style="margin-bottom:18px;">
        <div class="card-header">
          <div>
            <h3>${escapeHtml(activePlan.title)} · Exam: ${escapeHtml(activePlan.exam_date)}</h3>
            <div class="muted">Cap: ${activePlan.daily_hours}h/day · ${tasks.filter((t) => t.completed).length}/${tasks.length} tasks done</div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
            <select id="rev-plan-select">
              ${revPlans.map((p) => `<option value="${p.id}" ${p.id === activePlan.id ? "selected" : ""}>${escapeHtml(p.title)} (${escapeHtml(p.exam_date)})</option>`).join("")}
            </select>
            ${renderAiSourceBadge(activePlan.ai_source)}
            <button type="button" id="rev-reschedule-btn" data-id="${activePlan.id}" class="btn btn-secondary btn-sm">Reschedule Overdue</button>
            <button type="button" id="rev-del-plan-btn" data-id="${activePlan.id}" class="btn btn-sm btn-danger-soft">Delete Plan</button>
          </div>
        </div>

        <h4 style="margin:14px 0 8px;">7-Day Weekly Calendar</h4>
        <div class="calendar-7-grid">
          ${weekDays
            .map((d) => {
              const dayTasks = tasks.filter((t) => t.scheduled_date === d);
              const totalMin = dayTasks.reduce((acc, t) => acc + Number(t.duration_minutes || 0), 0);
              return `
                <div class="calendar-day-col">
                  <div class="calendar-day-head">
                    <strong>${escapeHtml(d.slice(5))}</strong>
                    <span class="muted">${totalMin}m</span>
                  </div>
                  <div class="calendar-day-items">
                    ${
                      dayTasks.length
                        ? dayTasks
                            .map(
                              (t) => `<div class="calendar-chip ${t.completed ? "done" : ""}">
                                <span>${escapeHtml(t.topic)}</span>
                                <small>${t.duration_minutes}m</small>
                              </div>`
                            )
                            .join("")
                        : `<span class="muted" style="font-size:11px;">Rest / Buffer</span>`
                    }
                  </div>
                </div>`;
            })
            .join("")}
        </div>

        <h4 style="margin:18px 0 8px;">Daily Revision Schedule</h4>
        <div class="list-stack">
          ${tasks
            .map(
              (t) => `
            <div class="list-item">
              <div style="display:flex;align-items:center;gap:10px;">
                <input type="checkbox" class="rev-task-chk" data-id="${t.id}" ${t.completed ? "checked" : ""} />
                <div>
                  <div style="${t.completed ? "text-decoration:line-through;color:var(--muted);" : "font-weight:600;"}">
                    ${escapeHtml(t.subject)} — ${escapeHtml(t.topic)}
                  </div>
                  <div class="muted">${escapeHtml(t.scheduled_date)} · ${t.duration_minutes} min · ${escapeHtml(t.suggested_activity)}</div>
                </div>
              </div>
              <span class="badge ${t.priority === "high" ? "badge-danger" : t.priority === "low" ? "badge-success" : "badge-purple"}">${escapeHtml(t.priority)}</span>
            </div>`
            )
            .join("")}
        </div>
      </div>
    `
        : ""
    }

    ${
      quickRes.recommended_tasks.length
        ? `<div class="card" style="margin-bottom:18px;background:var(--surface-soft);border-color:var(--lavender);">
            <h3>Recommended from Weak Topics</h3>
            <div class="list-stack" style="margin-top:8px;">
              ${quickRes.recommended_tasks
                .map(
                  (rt) => `<div class="list-item">
                    <div><strong>${escapeHtml(rt.title)}</strong><div class="muted">${escapeHtml(rt.reason)}</div></div>
                    <button class="btn btn-primary btn-sm accept-rec-btn" data-title="${escapeHtml(rt.title)}" data-topic="${escapeHtml(rt.topic_tag)}">Add Task</button>
                  </div>`
                )
                .join("")}
            </div>
          </div>`
        : ""
    }

    <div class="card">
      <h3>Quick Study Tasks (${quickRes.tasks.length})</h3>
      <form id="quick-task-form" class="form-row">
        <input id="task-title" type="text" placeholder="Task title" required style="flex:2;min-width:180px;" />
        <input id="task-topic" type="text" placeholder="Topic tag" style="flex:1;min-width:130px;" />
        <input id="task-deadline" type="date" />
        <select id="task-priority">
          <option value="medium">Medium</option>
          <option value="high">High</option>
          <option value="low">Low</option>
        </select>
        <button type="submit" class="btn btn-primary">Add Task</button>
      </form>
      <div class="list-stack" style="margin-top:12px;">
        ${
          quickRes.tasks.length
            ? quickRes.tasks
                .map(
                  (t) => `<div class="list-item">
                    <div style="display:flex;align-items:center;gap:10px;">
                      <input type="checkbox" class="quick-task-chk" data-id="${t.id}" ${t.completed ? "checked" : ""} />
                      <div>
                        <div style="${t.completed ? "text-decoration:line-through;color:var(--muted);" : "font-weight:600;"}">${escapeHtml(t.title)}</div>
                        <div class="muted">${t.topic_tag ? escapeHtml(t.topic_tag) + " · " : ""}${t.deadline ? "Due " + escapeHtml(t.deadline) : "No deadline"}</div>
                      </div>
                    </div>
                    <div style="display:flex;gap:8px;align-items:center;">
                      <span class="badge ${t.priority === "high" ? "badge-danger" : "badge-purple"}">${escapeHtml(t.priority)}</span>
                      <button type="button" class="btn btn-secondary btn-sm del-quick-task" data-id="${t.id}">Delete</button>
                    </div>
                  </div>`
                )
                .join("")
            : `<div class="muted">No quick tasks yet.</div>`
        }
      </div>
    </div>
  `;

  const generateRevPlan = async (allowOffline = false) => {
    const btn = container.querySelector("#rev-gen-btn");
    const errSlot = container.querySelector("#rev-error-slot");
    errSlot.innerHTML = "";
    btn.disabled = true;
    btn.textContent = "Scheduling...";

    const chapters = container
      .querySelector("#rev-chapters")
      .value.split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const completed = container
      .querySelector("#rev-completed")
      .value.split(",")
      .map((s) => s.trim())
      .filter(Boolean);

    try {
      const res = await api.generateRevisionPlan({
        title: container.querySelector("#rev-title").value.trim(),
        exam_date: container.querySelector("#rev-exam-date").value,
        daily_hours: Number(container.querySelector("#rev-daily-hours").value) || 2,
        preferred_session_minutes: Number(container.querySelector("#rev-session-min").value) || 45,
        language: container.querySelector("#rev-lang").value,
        topics: [
          {
            subject: container.querySelector("#rev-subject").value.trim(),
            chapters,
            difficulty: container.querySelector("#rev-difficulty").value,
            completed_chapters: completed,
          },
        ],
        allow_offline_fallback: allowOffline,
      });
      state.activeRevisionPlanId = res.revision_plan.id;
      showToast("Personalized revision plan created!");
      await refreshGlobalHeader();
      renderRevisionPlannerView(container, { state, setView, refreshGlobalHeader });
    } catch (err) {
      btn.disabled = false;
      btn.textContent = "Generate AI Schedule";
      errSlot.innerHTML = renderErrorBox(err, {
        retryId: "rev-retry-btn",
        offlineId: "rev-offline-btn",
      });
      errSlot.querySelector("#rev-retry-btn")?.addEventListener("click", () => generateRevPlan(false));
      errSlot.querySelector("#rev-offline-btn")?.addEventListener("click", () => generateRevPlan(true));
    }
  };

  container.querySelector("#rev-plan-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    generateRevPlan(false);
  });
  container.querySelector("#rev-plan-select")?.addEventListener("change", (e) => {
    state.activeRevisionPlanId = Number(e.target.value);
    renderRevisionPlannerView(container, { state, setView, refreshGlobalHeader });
  });
  container.querySelectorAll(".rev-task-chk").forEach((chk) =>
    chk.addEventListener("change", async () => {
      const res = await api.updateRevisionTask(Number(chk.dataset.id), { completed: chk.checked });
      if (res.xp_awarded) showToast("Revision session completed! +15 XP");
      await refreshGlobalHeader();
      renderRevisionPlannerView(container, { state, setView, refreshGlobalHeader });
    })
  );
  container.querySelector("#rev-reschedule-btn")?.addEventListener("click", async (e) => {
    const res = await api.rescheduleRevisionPlan(Number(e.currentTarget.dataset.id));
    showToast(`Rescheduled ${res.rescheduled_count} overdue task(s).`);
    renderRevisionPlannerView(container, { state, setView, refreshGlobalHeader });
  });
  container.querySelector("#rev-del-plan-btn")?.addEventListener("click", async (e) => {
    const id = Number(e.currentTarget.dataset.id);
    await api.deleteRevisionPlan(id);
    if (state.activeRevisionPlanId === id) state.activeRevisionPlanId = null;
    showToast("Revision plan deleted.");
    renderRevisionPlannerView(container, { state, setView, refreshGlobalHeader });
  });

  container.querySelectorAll(".accept-rec-btn").forEach((btn) =>
    btn.addEventListener("click", async () => {
      await api.createPlannerTask({ title: btn.dataset.title, topic_tag: btn.dataset.topic, priority: "high" });
      showToast(`Added "${btn.dataset.topic}" to tasks.`);
      renderRevisionPlannerView(container, { state, setView, refreshGlobalHeader });
    })
  );
  container.querySelector("#quick-task-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    await api.createPlannerTask({
      title: container.querySelector("#task-title").value.trim(),
      topic_tag: container.querySelector("#task-topic").value.trim(),
      deadline: container.querySelector("#task-deadline").value,
      priority: container.querySelector("#task-priority").value,
    });
    showToast("Task added!");
    renderRevisionPlannerView(container, { state, setView, refreshGlobalHeader });
  });
  container.querySelectorAll(".quick-task-chk").forEach((chk) =>
    chk.addEventListener("change", async () => {
      const res = await api.togglePlannerTask(Number(chk.dataset.id), chk.checked);
      if (res.xp_awarded) showToast("Task completed! +15 XP");
      await refreshGlobalHeader();
      renderRevisionPlannerView(container, { state, setView, refreshGlobalHeader });
    })
  );
  container.querySelectorAll(".del-quick-task").forEach((btn) =>
    btn.addEventListener("click", async () => {
      await api.deletePlannerTask(Number(btn.dataset.id));
      renderRevisionPlannerView(container, { state, setView, refreshGlobalHeader });
    })
  );
}

export async function renderFlashcardsView(container, { state, refreshGlobalHeader }) {
  const dueOnly = Boolean(state.flashcardsDueOnly);
  const [fcRes, filesRes] = await Promise.all([
    api.listFlashcards({ dueOnly }),
    api.listFiles(),
  ]);
  const cards = fcRes.flashcards || [];
  const readyDocs = (filesRes.materials || []).filter((m) => m.processing_status === "ready");
  const idx = Math.min(state.flashcardIndex || 0, Math.max(0, cards.length - 1));
  state.flashcardIndex = idx;
  const activeCard = cards[idx] || null;
  const defaultLang = state.progressData?.student?.preferred_language || "en";

  container.innerHTML = `
    <div class="grid-2" style="margin-bottom:18px;">
      <div class="card">
        <h3>Generate AI Flashcards</h3>
        <form id="fc-gen-form" class="practice-form-grid">
          <select id="fc-material">
            <option value="">From Topic (No Document)</option>
            ${readyDocs
              .map(
                (d) => `<option value="${d.id}" ${Number(state.selectedMaterialId) === d.id ? "selected" : ""}>📄 ${escapeHtml(d.title)}</option>`
              )
              .join("")}
          </select>
          <input id="fc-subject" type="text" value="General" placeholder="Subject" />
          <input id="fc-topic" type="text" placeholder="Topic (e.g. Operating Systems)" />
          <select id="fc-count">
            <option value="4">4 Cards</option>
            <option value="6" selected>6 Cards</option>
            <option value="10">10 Cards</option>
          </select>
          <select id="fc-lang">
            <option value="en" ${defaultLang === "en" ? "selected" : ""}>English</option>
            <option value="hi" ${defaultLang === "hi" ? "selected" : ""}>Hindi (हिन्दी)</option>
          </select>
          <button id="fc-gen-btn" type="submit" class="btn btn-primary">Generate Cards</button>
        </form>
        <div id="fc-error-slot"></div>
      </div>

      <div class="card">
        <h3>Add Custom Flashcard</h3>
        <form id="fc-create-form" class="practice-form-grid">
          <input id="fc-new-subject" type="text" value="General" placeholder="Subject" required />
          <input id="fc-new-topic" type="text" placeholder="Topic" required />
          <input id="fc-new-front" type="text" placeholder="Front (Question / Prompt)" required />
          <input id="fc-new-back" type="text" placeholder="Back (Answer)" required />
          <button type="submit" class="btn btn-secondary">Save Flashcard</button>
        </form>
      </div>
    </div>

    <div class="card">
      <div class="card-header">
        <div>
          <h3>Spaced Repetition Deck (${cards.length} shown · ${fcRes.due_count} due now)</h3>
          <p class="muted">Click the card to flip, then rate recall to schedule the next review interval.</p>
        </div>
        <div class="pill-group">
          <button type="button" class="pill-btn ${!dueOnly ? "active" : ""}" data-fc-filter="all">All Cards</button>
          <button type="button" class="pill-btn ${dueOnly ? "active" : ""}" data-fc-filter="due">Due Now (${fcRes.due_count})</button>
        </div>
      </div>

      ${
        activeCard
          ? `
            <div class="flashcard-stage">
              <div class="flashcard-meta-bar">
                <span class="badge badge-purple">${escapeHtml(activeCard.subject)} · ${escapeHtml(activeCard.topic)}</span>
                <span class="muted">Card ${idx + 1} of ${cards.length} · Interval: ${activeCard.interval_days}d · Next: ${escapeHtml(activeCard.next_review_at)}</span>
              </div>
              <div id="flashcard-flip-box" class="flashcard-box ${state.flashcardFlipped ? "flipped" : ""}" role="button" tabindex="0">
                <div class="flashcard-face flashcard-front">
                  <span class="dash-section-kicker">FRONT · CLICK TO FLIP</span>
                  <p>${escapeHtml(activeCard.front)}</p>
                  ${activeCard.hint ? `<small class="muted">Hint: ${escapeHtml(activeCard.hint)}</small>` : ""}
                </div>
                <div class="flashcard-face flashcard-back">
                  <span class="dash-section-kicker">BACK · ANSWER</span>
                  <p>${escapeHtml(activeCard.back)}</p>
                </div>
              </div>
              <div class="flashcard-controls">
                <button type="button" id="fc-prev-btn" class="btn btn-secondary btn-sm" ${idx <= 0 ? "disabled" : ""}>← Prev</button>
                <button type="button" class="btn btn-sm btn-danger-soft fc-rate-btn" data-rating="hard">Hard (1d)</button>
                <button type="button" class="btn btn-secondary btn-sm fc-rate-btn" data-rating="medium">Medium</button>
                <button type="button" class="btn btn-primary btn-sm fc-rate-btn" data-rating="easy">Easy</button>
                <button type="button" id="fc-next-btn" class="btn btn-secondary btn-sm" ${idx + 1 >= cards.length ? "disabled" : ""}>Next →</button>
                <button type="button" id="fc-del-btn" data-id="${activeCard.id}" class="btn btn-secondary btn-sm">Delete</button>
              </div>
            </div>
          `
          : renderEmptyState({
              icon: "🗂",
              title: dueOnly ? "All due cards reviewed!" : "No flashcards yet",
              subtitle: dueOnly
                ? "Switch to All Cards or generate new flashcards from your study notes."
                : "Generate flashcards from your Study Vault or create a custom card above.",
            })
      }
    </div>
  `;

  const generateCards = async (allowOffline = false) => {
    const btn = container.querySelector("#fc-gen-btn");
    const errSlot = container.querySelector("#fc-error-slot");
    errSlot.innerHTML = "";
    btn.disabled = true;
    btn.textContent = "Generating...";
    const matVal = container.querySelector("#fc-material").value;
    try {
      await api.generateFlashcards({
        material_id: matVal ? Number(matVal) : null,
        subject: container.querySelector("#fc-subject").value.trim() || "General",
        topic: container.querySelector("#fc-topic").value.trim(),
        count: Number(container.querySelector("#fc-count").value) || 6,
        language: container.querySelector("#fc-lang").value,
        allow_offline_fallback: allowOffline,
      });
      state.flashcardIndex = 0;
      state.flashcardFlipped = false;
      showToast("Flashcards generated!");
      await refreshGlobalHeader();
      renderFlashcardsView(container, { state, refreshGlobalHeader });
    } catch (err) {
      btn.disabled = false;
      btn.textContent = "Generate Cards";
      errSlot.innerHTML = renderErrorBox(err, {
        retryId: "fc-retry-btn",
        offlineId: "fc-offline-btn",
      });
      errSlot.querySelector("#fc-retry-btn")?.addEventListener("click", () => generateCards(false));
      errSlot.querySelector("#fc-offline-btn")?.addEventListener("click", () => generateCards(true));
    }
  };

  container.querySelector("#fc-gen-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    generateCards(false);
  });

  container.querySelector("#fc-create-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    await api.createFlashcard({
      subject: container.querySelector("#fc-new-subject").value.trim(),
      topic: container.querySelector("#fc-new-topic").value.trim(),
      front: container.querySelector("#fc-new-front").value.trim(),
      back: container.querySelector("#fc-new-back").value.trim(),
    });
    showToast("Flashcard saved!");
    renderFlashcardsView(container, { state, refreshGlobalHeader });
  });

  container.querySelectorAll("[data-fc-filter]").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.flashcardsDueOnly = btn.dataset.fcFilter === "due";
      state.flashcardIndex = 0;
      state.flashcardFlipped = false;
      renderFlashcardsView(container, { state, refreshGlobalHeader });
    })
  );

  const flipBox = container.querySelector("#flashcard-flip-box");
  if (flipBox) {
    const toggleFlip = () => {
      state.flashcardFlipped = !state.flashcardFlipped;
      flipBox.classList.toggle("flipped", state.flashcardFlipped);
    };
    flipBox.addEventListener("click", toggleFlip);
    flipBox.addEventListener("keydown", (e) => {
      if (e.key === " " || e.key === "Enter") {
        e.preventDefault();
        toggleFlip();
      }
    });
  }

  container.querySelector("#fc-prev-btn")?.addEventListener("click", () => {
    state.flashcardIndex = Math.max(0, state.flashcardIndex - 1);
    state.flashcardFlipped = false;
    renderFlashcardsView(container, { state, refreshGlobalHeader });
  });
  container.querySelector("#fc-next-btn")?.addEventListener("click", () => {
    state.flashcardIndex = Math.min(cards.length - 1, state.flashcardIndex + 1);
    state.flashcardFlipped = false;
    renderFlashcardsView(container, { state, refreshGlobalHeader });
  });

  container.querySelectorAll(".fc-rate-btn").forEach((btn) =>
    btn.addEventListener("click", async () => {
      const res = await api.reviewFlashcard(activeCard.id, btn.dataset.rating);
      showToast(`Scheduled next review in ${res.flashcard.interval_days} day(s)! (+5 XP)`);
      state.flashcardFlipped = false;
      if (state.flashcardIndex + 1 < cards.length) state.flashcardIndex += 1;
      await refreshGlobalHeader();
      renderFlashcardsView(container, { state, refreshGlobalHeader });
    })
  );

  container.querySelector("#fc-del-btn")?.addEventListener("click", async (e) => {
    await api.deleteFlashcard(Number(e.currentTarget.dataset.id));
    state.flashcardIndex = Math.max(0, state.flashcardIndex - 1);
    showToast("Flashcard deleted.");
    renderFlashcardsView(container, { state, refreshGlobalHeader });
  });
}

export async function renderAnalyticsView(container, { state, setView, refreshGlobalHeader }) {
  await refreshGlobalHeader();
  const ov = await api.getAnalyticsOverview();
  const p = ov.progress;
  const weekly = ov.weekly_activity || [];
  const maxEvents = Math.max(1, ...weekly.map((d) => Number(d.events) || 0));

  container.innerHTML = `
    <div class="grid-4">
      ${renderStatCard("Lessons Completed", `${p.completed_lessons} / ${p.total_lessons}`, `${p.lesson_progress_pct}% completed`, p.lesson_progress_pct)}
      ${renderStatCard("Quiz Accuracy", `${p.avg_quiz_score_pct}%`, `${p.total_quizzes} quiz attempts`, p.avg_quiz_score_pct)}
      ${renderStatCard("Revision Completion", `${ov.revision_completion_pct}%`, `${p.revision_tasks_completed} / ${p.revision_tasks_total} tasks`, ov.revision_completion_pct)}
      ${renderStatCard("Learning Streak", `${p.streak_days} days`, `Longest: ${p.longest_streak}d · ${ov.flashcard_stats.mastered}/${ov.flashcard_stats.total} cards mastered`)}
    </div>

    <div class="grid-2" style="margin-bottom:18px;">
      <div class="card">
        <h3>7-Day Activity</h3>
        <div class="weekly-chart" style="margin-top:16px;">
          ${weekly
            .map((d) => {
              const h = Math.max(8, Math.round(((Number(d.events) || 0) / maxEvents) * 100));
              return `<div class="weekly-bar-col">
                <div class="weekly-bar-track"><div class="weekly-bar-fill" style="height:${h}%"></div></div>
                <span>${escapeHtml(d.date.slice(5))}</span>
                <small class="muted">${d.events}</small>
              </div>`;
            })
            .join("")}
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h3>AI Study Coach Recommendations</h3>
            <p class="muted">Grounded in your actual quiz accuracy, revision completion, and flashcard backlog.</p>
          </div>
          <button type="button" id="ana-ai-rec-btn" class="btn btn-primary btn-sm">Analyze with Gemini</button>
        </div>
        <div id="ana-rec-slot">
          ${
            ov.recommendations?.length
              ? `<ul>${ov.recommendations.map((r) => `<li>${escapeHtml(r.suggestion)}</li>`).join("")}</ul>`
              : `<div class="muted">Click "Analyze with Gemini" or take a quiz to generate personalized focus recommendations.</div>`
          }
        </div>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <h3>Subject-wise Breakdown</h3>
        <div class="list-stack" style="margin-top:12px;">
          ${
            ov.subjects.length
              ? ov.subjects
                  .map(
                    (s) => `
                  <div class="list-item">
                    <div>
                      <strong>${escapeHtml(s.subject)}</strong>
                      <div class="muted">${s.materials_count} doc(s) · ${s.flashcards_count} flashcard(s)</div>
                    </div>
                    <span class="badge badge-purple">${s.revision_completed}/${s.revision_total} rev tasks</span>
                  </div>`
                  )
                  .join("")
              : `<div class="muted">No subject records yet.</div>`
          }
        </div>
      </div>

      <div class="card">
        <h3>Topic Accuracy (Weak vs. Strong)</h3>
        <div class="list-stack" style="margin-top:12px;">
          ${
            ov.topics.length
              ? ov.topics
                  .map(
                    (t) => `
                  <div class="list-item">
                    <div>
                      <strong>${escapeHtml(t.topic_tag)}</strong>
                      <div class="muted">${t.avg_accuracy}% accuracy (${t.attempts} attempts)</div>
                    </div>
                    <div style="display:flex;gap:6px;align-items:center;">
                      <span class="badge ${t.avg_accuracy >= 70 ? "badge-success" : "badge-danger"}">${t.avg_accuracy >= 70 ? "Strong" : "Needs Focus"}</span>
                      <button type="button" class="btn btn-primary btn-sm ana-practice-btn" data-topic="${escapeHtml(t.topic_tag)}">Practice</button>
                    </div>
                  </div>`
                  )
                  .join("")
              : `<div class="muted">Take a practice quiz to populate topic-wise performance.</div>`
          }
        </div>
      </div>
    </div>
  `;

  container.querySelector("#ana-ai-rec-btn")?.addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    const slot = container.querySelector("#ana-rec-slot");
    btn.disabled = true;
    btn.textContent = "Analyzing...";
    try {
      const lang = state.progressData?.student?.preferred_language || "en";
      const res = await api.getAiRecommendations(lang);
      slot.innerHTML = `
        <p><strong>${escapeHtml(res.focus_summary)}</strong></p>
        <ul>${res.recommendations.map((r) => `<li>${escapeHtml(r)}</li>`).join("")}</ul>
      `;
    } catch (err) {
      slot.innerHTML = renderErrorBox(err);
    } finally {
      btn.disabled = false;
      btn.textContent = "Analyze with Gemini";
    }
  });

  container.querySelectorAll(".ana-practice-btn").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.testDefaultTopic = btn.dataset.topic;
      state.practiceTab = "quiz";
      setView("practice");
    })
  );
}

export async function renderSettingsView(container, { applyTheme, refreshGlobalHeader }) {
  const data = await refreshGlobalHeader();
  const s = data.student;
  const ai = data.ai;
  const savedTheme = localStorage.getItem("learnmate_theme") || "system";

  container.innerHTML = `
    <div class="grid-2">
      <div class="card">
        <h3>Profile Settings</h3>
        <form id="settings-profile-form" class="auth-form" style="margin-top:12px;">
          <div class="auth-field">
            <label for="set-display-name">Display Name</label>
            <input id="set-display-name" type="text" value="${escapeHtml(s.display_name)}" required />
          </div>
          <div class="auth-field">
            <label for="set-username">Username</label>
            <input id="set-username" type="text" value="${escapeHtml(s.username)}" required />
          </div>
          <div class="auth-field">
            <label>Email</label>
            <input type="text" value="${escapeHtml(s.email || "")}" disabled />
          </div>
          <button type="submit" class="btn btn-primary">Save Profile</button>
        </form>
      </div>

      <div class="card">
        <h3>Learning &amp; AI Preferences</h3>
        <form id="settings-pref-form" class="auth-form" style="margin-top:12px;">
          <div class="auth-field">
            <label for="set-lang">Preferred Explanation Language</label>
            <select id="set-lang">
              <option value="en" ${(s.preferred_language || "en") === "en" ? "selected" : ""}>English</option>
              <option value="hi" ${s.preferred_language === "hi" ? "selected" : ""}>Hindi (हिन्दी)</option>
            </select>
          </div>
          <div class="auth-field">
            <label for="set-goal-min">Daily Study Goal (minutes)</label>
            <input id="set-goal-min" type="number" min="10" max="720" value="${s.daily_study_goal_minutes || 60}" />
          </div>
          <div class="auth-field">
            <label for="set-theme">Appearance Theme</label>
            <select id="set-theme">
              <option value="system" ${savedTheme === "system" ? "selected" : ""}>System Default</option>
              <option value="light" ${savedTheme === "light" ? "selected" : ""}>Clean Light Mode</option>
              <option value="dark" ${savedTheme === "dark" ? "selected" : ""}>Midnight Dark Mode</option>
            </select>
          </div>
          <button type="submit" class="btn btn-primary">Save Preferences</button>
        </form>

        <div style="margin-top:18px;padding-top:14px;border-top:1px solid var(--border);">
          <strong>AI Engine Status</strong>
          <div class="muted" style="margin-top:4px;">
            Provider: <strong>${escapeHtml(ai.provider)}</strong> · Model: <code>${escapeHtml(ai.model)}</code> · Configured: <strong>${ai.gemini_configured ? "Yes" : "No (Add GEMINI_API_KEY in .env)"}</strong>
          </div>
        </div>
      </div>
    </div>
  `;

  container.querySelector("#settings-profile-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api.updateStudent({
        display_name: container.querySelector("#set-display-name").value.trim(),
        username: container.querySelector("#set-username").value.trim(),
      });
      showToast("Profile updated!");
      await refreshGlobalHeader();
    } catch (err) {
      showToast(err.message);
    }
  });

  container.querySelector("#settings-pref-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api.updatePreferences({
        preferred_language: container.querySelector("#set-lang").value,
        daily_study_goal_minutes: Number(container.querySelector("#set-goal-min").value) || 60,
      });
      applyTheme(container.querySelector("#set-theme").value);
      showToast("Preferences saved!");
      await refreshGlobalHeader();
    } catch (err) {
      showToast(err.message);
    }
  });
}
