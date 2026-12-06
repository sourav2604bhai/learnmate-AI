import { api } from "./api.js";
import {
  escapeHtml,
  mountQuizRunner,
  renderCircularProgress,
  renderErrorBox,
  renderSkeleton,
  renderStatCard,
  showToast,
} from "./components.js";
import {
  renderDashboardView,
  renderSummarizerView,
  renderTutorView,
  renderVaultView,
} from "./views_learning.js";
import {
  renderAnalyticsView,
  renderFlashcardsView,
  renderPracticeArenaView,
  renderRevisionPlannerView,
  renderSettingsView,
} from "./views_practice.js";
import { renderAdminProctorView } from "./views_admin_proctor.js";
import { cleanupExamRoomResources } from "./views_exam_rooms.js";

const state = {
  view: "dashboard",
  progressData: null,
  plans: [],
  activePlanId: null,
  activeModuleId: null,
  showCreatePlanForm: false,
  selectedMaterialId: null,
  vaultPreviewId: null,
  vaultSubject: "",
  vaultSearch: "",
  tutorTab: "ask",
  activeConversationId: null,
  tutorPrefillTopic: "",
  activeSummaryId: null,
  practiceTab: "quiz",
  activeRevisionPlanId: null,
  flashcardsDueOnly: false,
  flashcardIndex: 0,
  flashcardFlipped: false,
  testDefaultTopic: null,
  autoStartTest: false,
  arenaDefaultTopic: null,
  arenaChallengedFriendId: null,
  arenaRoomCode: null,
  arenaRoomState: null,
  arenaAudioEnabled: true,
  arenaShowInvitePanel: false,
  arenaShowParticipants: false,
  leaderboardTimeframe: "all",
  leaderboardScope: "global",
  friendsLeaderboardTimeframe: "all",
  friendSearchQuery: "",
  friendSearchResults: null,
};

const VIEW_META = {
  dashboard: [
    "LearnMate AI 2.0",
    "Upload Your Notes. Understand Every Concept. Learn Smarter.",
  ],
  tutor: [
    "AI Personal Tutor",
    "Ask questions grounded in your uploaded PDFs, TXT notes, or learning plans.",
  ],
  vault: [
    "Smart Study Vault",
    "Upload, organize, preview, and search your PDF & TXT study materials.",
  ],
  summarizer: [
    "AI Summarizer",
    "Generate structured short, detailed, chapter-wise, and exam-ready summaries.",
  ],
  practice: [
    "Practice Arena",
    "Take AI quizzes from your notes, review history, or battle friends live.",
  ],
  planner: [
    "AI Revision Planner",
    "Build realistic exam revision schedules, weekly calendars, and study tasks.",
  ],
  flashcards: [
    "Flashcards & Spaced Repetition",
    "Generate AI flashcards and schedule reviews using SM-2 recall ratings.",
  ],
  analytics: [
    "Learning Analytics",
    "Track subject performance, quiz accuracy, study streaks, and weak topics.",
  ],
  friends: [
    "Friends",
    "Search students, manage friend requests, and challenge friends in Study Arena.",
  ],
  leaderboard: [
    "Leaderboard",
    "Compare your real XP and points with friends and peers.",
  ],
  settings: [
    "Profile & Settings",
    "Manage your profile, preferred explanation language, study goals, and theme.",
  ],
  admin_proctor: [
    "Admin Proctoring Dashboard",
    "Review proctored quiz attempts, suspicious activity timelines, and violation scores.",
  ],
};

const THEME_STORAGE_KEY = "learnmate_theme";
const systemDarkQuery = window.matchMedia("(prefers-color-scheme: dark)");

function applyTheme(choice) {
  const saved = choice || localStorage.getItem(THEME_STORAGE_KEY) || "system";
  localStorage.setItem(THEME_STORAGE_KEY, saved);
  const resolved = saved === "system" ? (systemDarkQuery.matches ? "dark" : "light") : saved;
  document.documentElement.setAttribute("data-theme", resolved);

  document.querySelectorAll(".theme-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.themeChoice === saved);
  });
}

systemDarkQuery.addEventListener("change", () => {
  if ((localStorage.getItem(THEME_STORAGE_KEY) || "system") === "system") {
    applyTheme("system");
  }
});

async function refreshGlobalHeader() {
  const [data, reqs] = await Promise.all([
    api.getProgress(),
    api.getFriendRequests().catch(() => ({ incoming: [], outgoing: [] })),
  ]);
  state.progressData = data;
  const s = data.student;
  const p = data.progress;
  document.getElementById("sidebar-profile").innerHTML = `
    <div class="profile-name">${escapeHtml(s.display_name)}</div>
    <div class="profile-username">@${escapeHtml(s.username)}</div>
    <div class="profile-meta">${p.total_xp} XP · ${p.total_points} pts · Rank #${data.rank ?? "-"}</div>
  `;
  const badge = document.getElementById("friends-nav-badge");
  if (badge) {
    const incomingCount = reqs.incoming?.length || 0;
    badge.textContent = incomingCount > 0 ? String(incomingCount) : "";
    badge.classList.toggle("hidden", incomingCount === 0);
  }
  const adminNav = document.getElementById("admin-proctor-nav");
  if (adminNav) {
    adminNav.classList.toggle("hidden", !s.is_admin);
  }
  const ai = data.ai;
  document.getElementById("ai-status-badge").textContent = ai.gemini_configured
    ? `AI: Gemini (${ai.model})`
    : "AI: Gemini Key Not Set";
  return data;
}

function setView(viewName) {
  if (!viewName) return;
  const legacyMap = { learn: "tutor", tests: "practice", arena: "practice", progress: "analytics" };
  const resolved = legacyMap[viewName] || viewName;
  if (viewName === "arena") state.practiceTab = "multiplayer";
  if (viewName === "tests") state.practiceTab = "quiz";

  if (state.view === "practice" && resolved !== "practice") {
    cleanupArenaConnections();
    cleanupExamRoomResources();
    if (typeof window.__learnmateActiveProctorCleanup === "function") {
      window.__learnmateActiveProctorCleanup();
    }
  }
  state.view = resolved;
  document.querySelectorAll(".nav-item[data-view]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === resolved);
  });
  const [title, sub] = VIEW_META[resolved] || VIEW_META.dashboard;
  document.getElementById("page-title").textContent = title;
  document.getElementById("page-subtitle").textContent = sub;
  renderCurrentView();
}

async function renderDashboard(container) {
  const [data, plannerData, weakData] = await Promise.all([
    refreshGlobalHeader(),
    api.getPlannerTasks(),
    api.getWeakTopics(),
  ]);
  const p = data.progress;
  const student = data.student;
  const focusTasks = plannerData.tasks.slice(0, 4);
  const topics = weakData.all_topics || [];
  const weakTopics = weakData.weak_topics || topics.filter((topic) => Number(topic.avg_accuracy) < 70);
  const firstWeak = weakTopics[0];
  const completion = Math.max(0, Math.min(100, Number(p.lesson_progress_pct) || 0));
  const greeting = (() => {
    const hour = new Date().getHours();
    return hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  })();

  document.getElementById("page-title").textContent = `${greeting}, ${student.display_name.split(" ")[0]} 👋`;
  document.getElementById("page-subtitle").textContent = "A little progress every day adds up. Here's your learning snapshot.";

  container.innerHTML = `
    <section class="dash-welcome-panel">
      <div class="dash-welcome-copy">
        <span class="dash-eyebrow"><span class="dash-live-dot"></span> YOUR PERSONAL LEARNING SPACE</span>
        <h2>Make today a <span>learning win.</span></h2>
        <p>Learn at your pace, strengthen the topics that matter, and keep moving forward.</p>
        <div class="dash-welcome-actions">
          <button class="btn btn-primary" data-nav="learn">Continue learning <span aria-hidden="true">→</span></button>
          <button class="btn btn-quiet" data-nav="tests">Practice a quiz</button>
        </div>
      </div>
      <div class="dash-welcome-orbit" aria-hidden="true">
        <div class="orbit-ring orbit-ring-one"></div><div class="orbit-ring orbit-ring-two"></div>
        <div class="orbit-core"><span>✦</span></div>
        <span class="orbit-spark spark-one">✧</span><span class="orbit-spark spark-two">✦</span>
      </div>
    </section>

    <section class="dash-stat-grid" aria-label="Learning statistics">
      <article class="dash-stat-card"><div class="dash-stat-top"><span class="dash-stat-icon icon-violet">✧</span><span class="dash-stat-label">TOTAL XP</span></div><strong>${Number(p.total_xp || 0).toLocaleString()}</strong><small>Your learning points</small></article>
      <article class="dash-stat-card"><div class="dash-stat-top"><span class="dash-stat-icon icon-blue">◉</span><span class="dash-stat-label">LESSON PROGRESS</span></div><strong>${completion}%</strong><small>${p.completed_lessons || 0} of ${p.total_lessons || 0} lessons completed</small><div class="dash-mini-track"><span style="width:${completion}%"></span></div></article>
      <article class="dash-stat-card"><div class="dash-stat-top"><span class="dash-stat-icon icon-teal">✓</span><span class="dash-stat-label">QUIZZES TAKEN</span></div><strong>${Number(p.total_quizzes || 0)}</strong><small>${Number(p.avg_quiz_score_pct || 0)}% average score</small></article>
      <article class="dash-stat-card"><div class="dash-stat-top"><span class="dash-stat-icon icon-amber">◎</span><span class="dash-stat-label">LEADERBOARD</span></div><strong>${data.rank ? `#${data.rank}` : "—"}</strong><small>${Number(p.total_points || 0).toLocaleString()} total points</small></article>
    </section>

    <section class="dash-main-grid">
      <article class="dash-panel dash-focus-panel">
        <div class="dash-panel-heading"><div><span class="dash-section-kicker">YOUR NEXT STEPS</span><h3>Focus this week</h3><p>Small tasks, meaningful progress.</p></div><button class="btn btn-secondary btn-sm" data-nav="planner">Open planner ↗</button></div>
        <div class="dash-task-list">
          ${focusTasks.length ? focusTasks.map((task) => `
            <label class="dash-task-row ${task.completed ? "is-complete" : ""}">
              <input type="checkbox" class="dash-task-chk" data-id="${task.id}" ${task.completed ? "checked" : ""} />
              <span class="dash-task-check" aria-hidden="true">✓</span>
              <span class="dash-task-title">${escapeHtml(task.title)}</span>
              <span class="dash-priority ${task.priority === "high" ? "priority-high" : ""}">${escapeHtml(task.priority || "normal")}</span>
            </label>`).join("") : `<div class="dash-empty-state"><span>✧</span><strong>Your study list is clear</strong><p>Add a goal in your planner and it will appear here.</p><button class="btn btn-secondary btn-sm" data-nav="planner">Create a study goal</button></div>`}
        </div>
      </article>

      <article class="dash-panel dash-ai-panel">
        <div class="dash-ai-icon">✦</div><span class="dash-section-kicker">PERSONALIZED INSIGHT</span>
        <h3>${firstWeak ? `Let's strengthen ${escapeHtml(firstWeak.topic_tag)}.` : "Your next learning win starts here."}</h3>
        <p>${firstWeak ? `Your recent performance suggests this topic could use a little more practice (${Math.round(Number(firstWeak.avg_accuracy) || 0)}% average). A short focused session can help.` : (p.total_quizzes ? "Keep building on your quiz progress. Try a new topic or revisit a lesson to reinforce what you've learned." : "Take your first practice quiz and LearnMate will start identifying the topics to focus on.")}</p>
        <button class="btn btn-primary" id="dash-ai-action">${firstWeak ? "Practice this topic →" : "Start a practice quiz →"}</button>
        <div class="dash-ai-foot"><span class="dash-live-dot"></span> Based on your learning activity</div>
      </article>
    </section>

    <section class="dash-bottom-grid">
      <article class="dash-panel">
        <div class="dash-panel-heading"><div><span class="dash-section-kicker">PERSONALIZED OVERVIEW</span><h3>Topic performance</h3><p>Based on your quiz attempts.</p></div><button class="btn btn-secondary btn-sm" data-nav="progress">View progress ↗</button></div>
        <div class="dash-topic-list">
          ${topics.length ? topics.slice(0, 4).map((topic) => {
            const accuracy = Math.max(0, Math.min(100, Number(topic.avg_accuracy) || 0));
            const status = accuracy >= 70 ? "On track" : accuracy >= 50 ? "Building" : "Needs focus";
            return `<div class="dash-topic-row"><div class="dash-topic-meta"><strong>${escapeHtml(topic.topic_tag)}</strong><span>${status} · ${accuracy}%</span></div><div class="dash-topic-track"><span class="${accuracy >= 70 ? "topic-good" : "topic-focus"}" style="width:${accuracy}%"></span></div></div>`;
          }).join("") : `<div class="dash-empty-inline">Your topic insights will appear after your first quiz.</div>`}
        </div>
      </article>
      <article class="dash-panel dash-quick-panel">
        <div class="dash-panel-heading"><div><span class="dash-section-kicker">JUMP BACK IN</span><h3>Quick actions</h3><p>Choose what you want to do next.</p></div></div>
        <button class="dash-quick-action" data-nav="learn"><span class="quick-action-icon">✧</span><span><strong>Ask AI Tutor</strong><small>Get help with a concept</small></span><b>→</b></button>
        <button class="dash-quick-action" data-nav="tests"><span class="quick-action-icon quick-blue">✓</span><span><strong>Take a practice test</strong><small>Check your understanding</small></span><b>→</b></button>
        <button class="dash-quick-action" data-nav="arena"><span class="quick-action-icon quick-amber">⚡</span><span><strong>Enter Study Arena</strong><small>Learn and compete</small></span><b>→</b></button>
      </article>
    </section>
  `;

  container.querySelectorAll("[data-nav]").forEach((el) => el.addEventListener("click", () => setView(el.dataset.nav)));
  container.querySelector("#dash-ai-action").addEventListener("click", () => {
    if (firstWeak) { state.testDefaultTopic = firstWeak.topic_tag; setView("tests"); }
    else setView("tests");
  });
  container.querySelectorAll(".dash-task-chk").forEach((chk) => {
    chk.addEventListener("change", async () => {
      const result = await api.togglePlannerTask(Number(chk.dataset.id), chk.checked);
      if (result.xp_awarded) showToast("Goal completed! +15 XP earned.");
      renderDashboard(container);
    });
  });
}

async function renderLearn(container) {
  const { plans } = await api.listPlans();
  state.plans = plans;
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
              </div>
            `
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
            <h3>AI Tutor</h3>
            <div id="tutor-chat-box" class="chat-box">
              ${
                detail.messages.length === 0
                  ? `<div class="muted">Ask anything about ${escapeHtml(activePlan.topic)}...</div>`
                  : detail.messages
                      .map((msg) => `<div class="chat-msg ${msg.role === "user" ? "user" : "assistant"}">${escapeHtml(msg.content)}</div>`)
                      .join("")
              }
            </div>
            <form id="tutor-form" class="form-row" style="margin-top:0;">
              <input id="tutor-input" type="text" value="${state.tutorPrefillTopic ? escapeHtml(`Help me understand ${state.tutorPrefillTopic} with a simple example.`) : ""}" placeholder="Ask a question..." required style="flex:1;" />
              <button type="submit" class="btn btn-primary">Send</button>
            </form>
          </div>
        </div>
      </div>
    `
        : ""
    }
  `;

  container.querySelector("#toggle-create-plan").addEventListener("click", () => {
    state.showCreatePlanForm = !state.showCreatePlanForm;
    renderLearn(container);
  });

  const planForm = container.querySelector("#create-plan-form");
  if (planForm) {
    planForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const topic = document.getElementById("plan-topic").value.trim();
      const level = document.getElementById("plan-level").value;
      const goal = document.getElementById("plan-goal").value.trim();
      const res = await api.createPlan({ topic, level, goal });
      state.activePlanId = res.plan.id;
      state.activeModuleId = res.plan.modules[0]?.id ?? null;
      state.showCreatePlanForm = false;
      showToast(`Created plan "${res.plan.topic}"!`);
      await refreshGlobalHeader();
      renderLearn(container);
    });
  }

  if (!activePlan) return;

  container.querySelector("#plan-selector").addEventListener("change", (e) => {
    state.activePlanId = Number(e.target.value);
    state.activeModuleId = null;
    renderLearn(container);
  });

  container.querySelectorAll(".module-card").forEach((el) => {
    el.addEventListener("click", (e) => {
      if (e.target.classList.contains("mod-check")) return;
      state.activeModuleId = Number(el.dataset.modId);
      renderLearn(container);
    });
  });

  container.querySelectorAll(".mod-check").forEach((chk) => {
    chk.addEventListener("change", async () => {
      const modId = Number(chk.dataset.modId);
      const res = await api.toggleModule(modId, chk.checked);
      if (res.xp_awarded) showToast("Lesson completed! +25 XP earned.");
      await refreshGlobalHeader();
      renderLearn(container);
    });
  });

  const quizBtn = container.querySelector("#take-mod-quiz-btn");
  if (quizBtn && activeMod) {
    quizBtn.addEventListener("click", () => {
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
  }

  container.querySelector("#tutor-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = container.querySelector("#tutor-input");
    const message = input.value.trim();
    if (!message) return;
    input.value = "";
    await api.sendTutorMessage({
      plan_id: activePlan.id,
      module_id: activeMod?.id ?? null,
      message,
    });
    renderLearn(container);
  });
}

async function renderTests(container) {
  const [weakData, plansData] = await Promise.all([api.getWeakTopics(), api.listPlans()]);
  const defaultTopic =
    state.testDefaultTopic ||
    weakData.weak_topics[0]?.topic_tag ||
    plansData.plans[0]?.topic ||
    "Python Fundamentals";

  const renderWeakChips = (topics) =>
    topics.length
      ? `<span class="muted">Recommended weak topics:</span>
         ${topics
           .map((w) => `<button type="button" class="btn btn-secondary btn-sm quick-test-topic" data-topic="${escapeHtml(w.topic_tag)}">${escapeHtml(w.topic_tag)} (${w.avg_accuracy}%)</button>`)
           .join("")}`
      : `<span class="muted">No weak topics right now — great job!</span>`;

  container.innerHTML = `
    <div class="card" style="margin-bottom:18px;">
      <h2>Take a Practice Test</h2>
      <p class="muted">Quiz results automatically update your Weak Topics Analysis, Study Planner recommendations, and XP.</p>
      <div id="tests-weak-topics-bar" class="form-row" style="align-items:center;">
        ${renderWeakChips(weakData.weak_topics)}
      </div>
      <form id="test-form" class="form-row">
        <input id="test-topic" type="text" value="${escapeHtml(defaultTopic)}" placeholder="Enter a topic to test" required style="flex:2;min-width:200px;" />
        <select id="test-level">
          <option value="Beginner">Beginner</option>
          <option value="Intermediate">Intermediate</option>
          <option value="Advanced">Advanced</option>
        </select>
        <button type="submit" class="btn btn-primary">Start Test</button>
      </form>
    </div>
    <div id="test-quiz-slot"></div>
  `;

  const bindQuickTopicButtons = () => {
    container.querySelectorAll(".quick-test-topic").forEach((btn) => {
      btn.addEventListener("click", () => {
        const input = document.getElementById("test-topic");
        if (input) input.value = btn.dataset.topic;
      });
    });
  };
  bindQuickTopicButtons();

  const startTestQuiz = async (topicTag, level = "Beginner") => {
    if (!topicTag) return;
    state.testDefaultTopic = topicTag;
    const topicInput = document.getElementById("test-topic");
    if (topicInput) topicInput.value = topicTag;
    await mountQuizRunner({
      container: document.getElementById("test-quiz-slot"),
      topicTag,
      level,
      mode: "lesson_quiz",
      count: 3,
      onComplete: async () => {
        const [, refreshedWeak] = await Promise.all([
          refreshGlobalHeader(),
          api.getWeakTopics(),
          api.getPlannerTasks(),
        ]);
        const bar = document.getElementById("tests-weak-topics-bar");
        if (bar && refreshedWeak) {
          bar.innerHTML = renderWeakChips(refreshedWeak.weak_topics || []);
          bindQuickTopicButtons();
        }
      },
    });
  };

  container.querySelector("#test-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const topicTag = document.getElementById("test-topic").value.trim();
    const level = document.getElementById("test-level").value;
    await startTestQuiz(topicTag, level);
  });

  if (state.autoStartTest && state.testDefaultTopic) {
    const topicToRun = state.testDefaultTopic;
    state.autoStartTest = false;
    await startTestQuiz(topicToRun, document.getElementById("test-level").value);
  }
}

async function renderProgress(container) {
  const data = await refreshGlobalHeader();
  const p = data.progress;

  container.innerHTML = `
    <div class="grid-4">
      ${renderStatCard("Lessons Completed", `${p.completed_lessons} / ${p.total_lessons}`, `${p.lesson_progress_pct}% complete`, p.lesson_progress_pct)}
      ${renderStatCard("Quiz Accuracy", `${p.avg_quiz_score_pct}%`, `${p.total_quizzes} quiz attempts`, p.avg_quiz_score_pct)}
      ${renderStatCard("Total XP & Points", `${p.total_xp} XP`, `${p.total_points} total points`)}
      ${renderStatCard("Leaderboard Rank", `#${data.rank ?? "-"}`, `${p.completed_tasks} / ${p.total_tasks} tasks done`)}
    </div>

    <div class="grid-2">
      <div class="card">
        <h2>Weak Topics Analysis</h2>
        <p class="muted">Topics below 70% quiz accuracy need extra practice.</p>
        <div class="list-stack" style="margin-top:12px;">
          ${
            p.weak_topics.length === 0
              ? `<div class="muted">No weak topics detected yet. Take a test to evaluate your skills!</div>`
              : p.weak_topics
                  .map(
                    (wt) => `
                  <div class="list-item">
                    <div>
                      <strong>${escapeHtml(wt.topic_tag)}</strong>
                      <div class="muted">Avg accuracy: ${wt.avg_accuracy}% (${wt.attempts} attempts)</div>
                    </div>
                    <div style="display:flex;gap:6px;">
                      <button class="btn btn-secondary btn-sm add-weak-task" data-topic="${escapeHtml(wt.topic_tag)}">+ Plan</button>
                      <button class="btn btn-primary btn-sm practice-weak-btn" data-topic="${escapeHtml(wt.topic_tag)}">Practice</button>
                    </div>
                  </div>
                `
                  )
                  .join("")
          }
        </div>
      </div>

      <div class="card">
        <h2>Strong Topics</h2>
        <p class="muted">Topics where you score 70% or higher.</p>
        <div class="list-stack" style="margin-top:12px;">
          ${
            p.strong_topics.length === 0
              ? `<div class="muted">Score 70%+ on quizzes to build strong topics.</div>`
              : p.strong_topics
                  .map(
                    (st) => `
                  <div class="list-item">
                    <div>
                      <strong>${escapeHtml(st.topic_tag)}</strong>
                      <div class="muted">${st.avg_accuracy}% accuracy</div>
                    </div>
                    <span class="badge badge-success">Strong</span>
                  </div>
                `
                  )
                  .join("")
          }
        </div>
      </div>
    </div>
  `;

  container.querySelectorAll(".add-weak-task").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const topic = btn.dataset.topic;
      await api.createPlannerTask({
        title: `Practice weak topic: ${topic}`,
        topic_tag: topic,
        priority: "high",
      });
      showToast(`Added "${topic}" to Study Planner.`);
    });
  });

  container.querySelectorAll(".practice-weak-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.testDefaultTopic = btn.dataset.topic;
    setView("tests");
    });
  });
}

async function renderPlanner(container) {
  const data = await api.getPlannerTasks();

  container.innerHTML = `
    ${
      data.recommended_tasks.length
        ? `
      <div class="card" style="margin-bottom:18px;border-color:var(--lavender);background:var(--surface-soft);">
        <h3>Recommended from Weak Topics</h3>
        <div class="list-stack" style="margin-top:8px;">
          ${data.recommended_tasks
            .map(
              (rt) => `
            <div class="list-item">
              <div>
                <strong>${escapeHtml(rt.title)}</strong>
                <div class="muted">${escapeHtml(rt.reason)}</div>
              </div>
              <button class="btn btn-primary btn-sm accept-rec-btn" data-title="${escapeHtml(rt.title)}" data-topic="${escapeHtml(rt.topic_tag)}">Add Task</button>
            </div>
          `
            )
            .join("")}
        </div>
      </div>
    `
        : ""
    }

    <div class="card" style="margin-bottom:18px;">
      <h3>Add Study Task</h3>
      <form id="task-form" class="form-row">
        <input id="task-title" type="text" placeholder="Task title" required style="flex:2;min-width:200px;" />
        <input id="task-topic" type="text" placeholder="Topic tag (optional)" style="flex:1;min-width:140px;" />
        <input id="task-deadline" type="date" />
        <select id="task-priority">
          <option value="medium">Medium</option>
          <option value="high">High</option>
          <option value="low">Low</option>
        </select>
        <button type="submit" class="btn btn-primary">Add Task</button>
      </form>
    </div>

    <div class="card">
      <h3>Your Study Tasks</h3>
      <div class="list-stack" style="margin-top:10px;">
        ${
          data.tasks.length === 0
            ? `<div class="muted">No tasks yet. Add one above!</div>`
            : data.tasks
                .map(
                  (t) => `
                <div class="list-item">
                  <div style="display:flex;align-items:center;gap:10px;">
                    ${
  t.title.startsWith("Practice weak topic:")
    ? `<span class="badge ${t.completed ? "badge-success" : "badge-purple"}">
        ${t.completed ? "Completed" : "Needs Practice"}
       </span>`
    : `<input type="checkbox" class="task-check" data-id="${t.id}" ${t.completed ? "checked" : ""} />`
}
                    <div>
                      <div style="${t.completed ? "text-decoration:line-through;color:var(--muted);" : "font-weight:600;"}">
                        ${escapeHtml(t.title)}
                      </div>
                      <div class="muted">
                        ${t.topic_tag ? escapeHtml(t.topic_tag) + " · " : ""}
                        ${t.deadline ? "Due " + escapeHtml(t.deadline) : "No deadline"}
                      </div>
                    </div>
                  </div>
                  <div style="display:flex;align-items:center;gap:8px;">
                    <span class="badge ${t.priority === "high" ? "badge-danger" : t.priority === "low" ? "badge-success" : "badge-purple"}">${escapeHtml(t.priority)}</span>
                    ${
  t.title.startsWith("Practice weak topic:") && !t.completed
    ? `<button class="btn btn-primary btn-sm practice-planner-weak-btn" data-topic="${escapeHtml(t.topic_tag)}">Practice Now</button>`
    : ""
}
<button class="btn btn-secondary btn-sm del-task" data-id="${t.id}">Delete</button>
                  </div>
                </div>
              `
                )
                .join("")
        }
      </div>
    </div>
  `;

  container.querySelectorAll(".accept-rec-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await api.createPlannerTask({
        title: btn.dataset.title,
        topic_tag: btn.dataset.topic,
        priority: "high",
      });
      showToast(`Added "${btn.dataset.topic}" to Study Planner!`);
      renderPlanner(container);
    });
  });

  container.querySelectorAll(".practice-planner-weak-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const topic = (btn.dataset.topic || "").trim();
      state.testDefaultTopic = topic;
      state.autoStartTest = true;
      setView("tests");
    });
  });

  container.querySelector("#task-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    await api.createPlannerTask({
      title: document.getElementById("task-title").value.trim(),
      topic_tag: document.getElementById("task-topic").value.trim(),
      deadline: document.getElementById("task-deadline").value,
      priority: document.getElementById("task-priority").value,
    });
    showToast("Task added!");
    renderPlanner(container);
  });

  container.querySelectorAll(".task-check").forEach((chk) => {
    chk.addEventListener("change", async () => {
      const res = await api.togglePlannerTask(Number(chk.dataset.id), chk.checked);
      if (res.xp_awarded) showToast("Task completed! +15 XP earned.");
      await refreshGlobalHeader();
      renderPlanner(container);
    });
  });

  container.querySelectorAll(".del-task").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await api.deletePlannerTask(Number(btn.dataset.id));
      renderPlanner(container);
    });
  });
}

let arenaWs = null;
let arenaTimerInterval = null;
let arenaPollInterval = null;
let arenaLocalRemaining = 0;

function cleanupArenaConnections() {
  if (arenaWs) {
    try {
      arenaWs.close();
    } catch {
      // ignore
    }
    arenaWs = null;
  }
  if (arenaTimerInterval) {
    clearInterval(arenaTimerInterval);
    arenaTimerInterval = null;
  }
  if (arenaPollInterval) {
    clearInterval(arenaPollInterval);
    arenaPollInterval = null;
  }
}

function playArenaTone(type) {
  if (!state.arenaAudioEnabled) return;
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.connect(gain);
    gain.connect(ctx.destination);
    const now = ctx.currentTime;
    if (type === "correct") {
      osc.type = "sine";
      osc.frequency.setValueAtTime(523.25, now);
      osc.frequency.exponentialRampToValueAtTime(783.99, now + 0.14);
      gain.gain.setValueAtTime(0.08, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.22);
      osc.start(now);
      osc.stop(now + 0.23);
    } else if (type === "wrong") {
      osc.type = "triangle";
      osc.frequency.setValueAtTime(240, now);
      osc.frequency.exponentialRampToValueAtTime(165, now + 0.16);
      gain.gain.setValueAtTime(0.08, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.22);
      osc.start(now);
      osc.stop(now + 0.23);
    } else {
      osc.type = "sine";
      osc.frequency.setValueAtTime(660, now);
      gain.gain.setValueAtTime(0.04, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.12);
      osc.start(now);
      osc.stop(now + 0.13);
    }
  } catch {
    // ignore audio restrictions
  }
}

function connectArenaRealtime(roomCode, container) {
  cleanupArenaConnections();

  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  const wsUrl = `${protocol}//${window.location.host}/ws/arena/${encodeURIComponent(roomCode)}`;

  const startPollingFallback = () => {
    if (arenaPollInterval) return;
    arenaPollInterval = setInterval(async () => {
      if (state.view !== "practice" || state.practiceTab !== "multiplayer" || state.arenaRoomCode !== roomCode) {
        cleanupArenaConnections();
        return;
      }
      try {
        const res = await api.getArenaRoom(roomCode);
        if (res.room) {
          state.arenaRoomState = res.room;
          renderArenaRoomView(container);
        }
      } catch {
        // ignore transient poll errors
      }
    }, 2500);
  };

  try {
    arenaWs = new WebSocket(wsUrl);
    arenaWs.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (msg.type === "room_state" && msg.room) {
          state.arenaRoomState = msg.room;
          renderArenaRoomView(container);
        } else if (msg.type === "reaction" && msg.emoji) {
          showToast(`${msg.display_name} reacted ${msg.emoji}`);
        }
      } catch {
        // ignore malformed payload
      }
    };
    arenaWs.onerror = () => startPollingFallback();
    arenaWs.onclose = () => {
      if (state.view === "practice" && state.practiceTab === "multiplayer" && state.arenaRoomCode === roomCode) {
        startPollingFallback();
      }
    };
  } catch {
    startPollingFallback();
  }
}

function renderArenaRoomView(container) {
  const room = state.arenaRoomState;
  if (!room) return;

  const questions = room.questions || [];
  const currentQ = questions[room.current_question_index] || questions[0];
  const players = room.players || [];
  const isFinished = room.status === "finished";
  const letters = ["A", "B", "C", "D"];

  arenaLocalRemaining = Number(room.timer_remaining ?? room.timer_seconds ?? 30);
  if (arenaTimerInterval) {
    clearInterval(arenaTimerInterval);
    arenaTimerInterval = null;
  }
  if (!isFinished && !room.timer_paused) {
    arenaTimerInterval = setInterval(() => {
      if (arenaLocalRemaining > 0) {
        arenaLocalRemaining -= 1;
        const timerEl = document.getElementById("arena-timer-value");
        if (timerEl) {
          timerEl.textContent = `${arenaLocalRemaining}s`;
          timerEl.closest(".arena-timer-pill")?.classList.toggle("is-low", arenaLocalRemaining <= 5);
        }
      }
    }, 1000);
  }

  const progressPct = questions.length
    ? Math.round(((room.current_question_index + 1) / questions.length) * 100)
    : 0;
  const myAnswered = currentQ?.my_selected_index !== null && currentQ?.my_selected_index !== undefined;
  const isRevealed = isFinished || myAnswered;
  const mePlayer = players.find((p) => p.is_current_user);

  container.innerHTML = `
    <div class="arena-shell">
      <div class="arena-topbar card">
        <div class="arena-topbar-left">
          <span class="badge badge-purple">${escapeHtml(room.level)}</span>
          <div>
            <h2 style="margin:0;font-size:17px;">${escapeHtml(room.topic_tag)}</h2>
            <div class="muted" style="margin:2px 0 0;">
              Room <strong>#${escapeHtml(room.room_code)}</strong> · ${players.length} ${players.length === 1 ? "player" : "players"} · ${escapeHtml(room.ai_source)}
            </div>
          </div>
        </div>
        <div class="arena-topbar-actions">
          <button type="button" id="arena-copy-code" class="btn btn-secondary btn-sm" title="Copy room code">Copy Code: ${escapeHtml(room.room_code)}</button>
          <span class="arena-live-pill ${isFinished ? "is-finished" : ""}">
            <span class="dash-live-dot"></span> ${isFinished ? "Finished" : "Live Room"}
          </span>
          <button type="button" id="arena-leave-room" class="btn btn-secondary btn-sm">Lobby</button>
        </div>
      </div>

      <div class="arena-grid">
        <!-- LEFT PANEL: GAME -->
        <section class="card arena-panel arena-game-panel" aria-label="Game panel">
          ${
            isFinished
              ? `<div class="arena-finished-banner">
                  <div>
                    <span class="dash-section-kicker">MATCH COMPLETE</span>
                    <h3>Final Score: ${mePlayer ? `${mePlayer.score} pts (${mePlayer.correct_count}/${questions.length} correct)` : "Match Ended"}</h3>
                    <p class="muted" style="margin:4px 0 0;">XP and points have been recorded to your Leaderboard and Progress.</p>
                  </div>
                  <button type="button" id="arena-play-again" class="btn btn-primary btn-sm">New Match</button>
                </div>`
              : ""
          }

          <div class="arena-game-header">
            <div>
              <span class="arena-q-badge">Question ${room.current_question_index + 1} of ${questions.length}</span>
              <div class="arena-progress-track" aria-label="Question progress">
                <div class="arena-progress-fill" style="width:${progressPct}%"></div>
              </div>
            </div>
            <div class="arena-timer-pill ${room.timer_paused ? "is-paused" : ""} ${arenaLocalRemaining <= 5 && !isFinished ? "is-low" : ""}">
              <span aria-hidden="true">⏱</span>
              <span id="arena-timer-value">${isFinished ? "Done" : room.timer_paused ? "Paused" : `${arenaLocalRemaining}s`}</span>
            </div>
          </div>

          ${
            currentQ
              ? `<div class="arena-question-body">
                  <h3 class="arena-question-text">${escapeHtml(currentQ.question)}</h3>
                  <div class="arena-options-grid">
                    ${currentQ.options
                      .map((opt, idx) => {
                        const isSelected = currentQ.my_selected_index === idx;
                        const isCorrectOpt = isRevealed && currentQ.correct_index === idx;
                        const isWrongOpt = isRevealed && isSelected && currentQ.correct_index !== idx;
                        const stateCls = isCorrectOpt
                          ? "correct"
                          : isWrongOpt
                          ? "wrong"
                          : isSelected
                          ? "selected"
                          : "";
                        const pct = currentQ.option_percentages ? currentQ.option_percentages[idx] : null;
                        return `
                          <button
                            type="button"
                            class="arena-option-card ${stateCls}"
                            data-opt-idx="${idx}"
                            ${myAnswered || isFinished ? "disabled" : ""}
                          >
                            <span class="arena-opt-letter">${letters[idx] || idx + 1}</span>
                            <span class="arena-opt-text">${escapeHtml(opt)}</span>
                            ${
                              pct !== null && isRevealed
                                ? `<span class="arena-opt-pct">${pct}%</span>`
                                : `<span class="answer-indicator" aria-hidden="true">${isCorrectOpt ? "✓" : isWrongOpt ? "✕" : isSelected ? "✓" : ""}</span>`
                            }
                          </button>
                        `;
                      })
                      .join("")}
                  </div>
                  ${
                    isRevealed && currentQ.explanation
                      ? `<div class="arena-explanation ${currentQ.my_is_correct ? "is-correct" : ""}">
                          <strong>${currentQ.my_is_correct ? "Correct!" : myAnswered ? "Explanation:" : "Answer Revealed:"}</strong>
                          ${escapeHtml(currentQ.explanation)}
                        </div>`
                      : ""
                  }
                </div>`
              : `<div class="muted">No questions available in this room.</div>`
          }

          <div class="arena-reactions-row">
            <button type="button" id="arena-audio-toggle" class="btn btn-secondary btn-sm">
              ${state.arenaAudioEnabled ? "🔊 Sound On" : "🔇 Muted"}
            </button>
            <div class="arena-reaction-group" aria-label="Live reactions">
              ${["🔥", "👏", "⚡", "🤔"]
                .map((emoji) => `<button type="button" class="arena-react-btn" data-emoji="${emoji}" title="Send reaction">${emoji}</button>`)
                .join("")}
            </div>
          </div>
        </section>

        <!-- MIDDLE PANEL: PLAYERS -->
        <section id="arena-players-panel" class="card arena-panel arena-players-panel" aria-label="Players panel">
          <div class="card-header">
            <div>
              <span class="dash-section-kicker">LIVE STANDINGS</span>
              <h3>Players (${players.length})</h3>
            </div>
          </div>
          <div class="arena-players-list">
            ${players
              .map((p) => {
                let statusBadge = `<span class="badge badge-purple">Thinking...</span>`;
                if (p.current_answered) {
                  if (p.current_is_correct === true) {
                    statusBadge = `<span class="badge badge-success">✓ Correct</span>`;
                  } else if (p.current_is_correct === false) {
                    statusBadge = `<span class="badge badge-danger">✕ Wrong</span>`;
                  } else {
                    statusBadge = `<span class="badge badge-success">Answered</span>`;
                  }
                }
                return `
                  <div class="arena-player-row ${p.is_current_user ? "is-me" : ""}">
                    <div class="arena-player-rank">#${p.rank}</div>
                    <div class="arena-player-info">
                      <div class="arena-player-name">
                        <strong>${escapeHtml(p.display_name)}</strong>
                        ${p.is_current_user ? `<span class="badge badge-purple">You</span>` : ""}
                        ${p.is_host ? `<span class="badge badge-warning">Host</span>` : ""}
                      </div>
                      <div class="muted" style="margin:0;font-size:12px;">
                        @${escapeHtml(p.username)} · ${p.correct_count}/${p.answered_count} correct
                      </div>
                    </div>
                    <div class="arena-player-right">
                      <div class="arena-player-score">${p.score} pts</div>
                      ${statusBadge}
                    </div>
                  </div>
                `;
              })
              .join("")}
          </div>
        </section>

        <!-- RIGHT PANEL: QUESTIONS -->
        <section class="card arena-panel arena-questions-panel" aria-label="Questions panel">
          <div class="card-header">
            <div>
              <span class="dash-section-kicker">ROUND OVERVIEW</span>
              <h3>Questions (${questions.length})</h3>
            </div>
          </div>
          <div class="arena-questions-list">
            ${questions
              .map((q) => {
                const stateLabel =
                  q.state === "current"
                    ? "Current"
                    : q.state === "answered"
                    ? "Answered"
                    : q.state === "completed"
                    ? "Completed"
                    : "Upcoming";
                const statText =
                  q.answer_count > 0 && q.accuracy_pct !== null
                    ? `${q.accuracy_pct}% correct (${q.answer_count} ${q.answer_count === 1 ? "answer" : "answers"})`
                    : "No answers yet";
                return `
                  <button
                    type="button"
                    class="arena-q-item state-${q.state} is-clickable"
                    data-jump-q="${q.index}"
                    
                  >
                    <div class="arena-q-item-top">
                      <strong>Q${q.index + 1}</strong>
                      <span class="badge ${q.state === "current" ? "badge-purple" : q.state === "answered" ? "badge-success" : "badge-warning"}">${stateLabel}</span>
                    </div>
                    <div class="arena-q-preview">${escapeHtml(q.question)}</div>
                    <div class="arena-q-stat">${statText}</div>
                  </button>
                `;
              })
              .join("")}
          </div>
        </section>
      </div>

      <!-- BOTTOM CONTROL BAR -->
      <div class="card arena-control-bar">
        <div class="arena-control-group">
          <button type="button" id="arena-prev-q" class="btn btn-secondary btn-sm" ${room.current_question_index <= 0 || isFinished ? "disabled" : ""}>← Previous</button>
          <button type="button" id="arena-next-q" class="btn btn-primary btn-sm" ${isFinished || room.current_question_index + 1 >= questions.length ? "disabled" : ""}>
            Next Question →
          </button>
          ${
            room.is_host
              ? `
                <button type="button" id="arena-toggle-timer" class="btn btn-secondary btn-sm" ${isFinished ? "disabled" : ""}>
                  ${room.timer_paused ? "▶ Resume Timer" : "⏸ Pause Timer"}
                </button>
                <button type="button" id="arena-reset-timer" class="btn btn-secondary btn-sm" ${isFinished ? "disabled" : ""}>↻ Reset Timer</button>
              `
              : ""
          }
        </div>
        <div class="arena-control-group">
          <button type="button" id="arena-invite-toggle" class="btn btn-secondary btn-sm" ${isFinished ? "disabled" : ""}>+ Invite Players</button>
          <button type="button" id="arena-participants-btn" class="btn btn-secondary btn-sm">Participants (${players.length})</button>
          ${
            room.is_host && !isFinished
              ? `<button type="button" id="arena-finish-game" class="btn btn-primary btn-sm">Finish Game</button>`
              : ""
          }
        </div>
      </div>

      <div id="arena-invite-drawer" class="card ${state.arenaShowInvitePanel ? "" : "hidden"}" style="margin-top:12px;">
        <div class="card-header">
          <div>
            <h3>Invite Friends to Room #${escapeHtml(room.room_code)}</h3>
            <p class="muted" style="margin:2px 0 0;">Share the room code or send a direct invite to your accepted friends.</p>
          </div>
          <button type="button" id="arena-close-invite" class="btn btn-secondary btn-sm">Close</button>
        </div>
        <div id="arena-invite-friends-list" class="list-stack">
          <div class="muted">Loading friends...</div>
        </div>
      </div>
    </div>
  `;

  // Wire Arena Room events
  container.querySelector("#arena-copy-code")?.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(room.room_code);
      showToast(`Room code ${room.room_code} copied!`);
    } catch {
      showToast(`Room code: ${room.room_code}`);
    }
  });

  container.querySelector("#arena-leave-room")?.addEventListener("click", () => {
    cleanupArenaConnections();
    state.arenaRoomCode = null;
    state.arenaRoomState = null;
    state.arenaShowInvitePanel = false;
    renderArena(container);
  });

  container.querySelector("#arena-play-again")?.addEventListener("click", () => {
    cleanupArenaConnections();
    state.arenaRoomCode = null;
    state.arenaRoomState = null;
    state.arenaShowInvitePanel = false;
    renderArena(container);
  });

  container.querySelectorAll(".arena-option-card").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (btn.disabled) return;
      const optIdx = Number(btn.dataset.optIdx);
      container.querySelectorAll(".arena-option-card").forEach((b) => (b.disabled = true));
      try {
        const res = await api.submitArenaAnswer(room.room_code, {
          question_index: room.current_question_index,
          selected_index: optIdx,
          time_remaining: arenaLocalRemaining,
        });
        playArenaTone(res.is_correct ? "correct" : "wrong");
        state.arenaRoomState = res.room;
        renderArenaRoomView(container);
      } catch (err) {
        showToast(err.message);
        renderArenaRoomView(container);
      }
    });
  });

  container.querySelector("#arena-audio-toggle")?.addEventListener("click", () => {
    state.arenaAudioEnabled = !state.arenaAudioEnabled;
    if (state.arenaAudioEnabled) playArenaTone("tick");
    renderArenaRoomView(container);
  });

  container.querySelectorAll(".arena-react-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const emoji = btn.dataset.emoji;
      if (arenaWs && arenaWs.readyState === WebSocket.OPEN) {
        arenaWs.send(JSON.stringify({ type: "reaction", emoji }));
      } else {
        showToast(`You reacted ${emoji}`);
      }
    });
  });

  const runControl = async (action, questionIndex = null) => {
      try {
        const res = await api.controlArenaRoom(room.room_code, {
          action,
          question_index: questionIndex,
        });
        state.arenaRoomState = res.room;
        if (action === "finish_game" || res.room?.status === "finished") {
          await refreshGlobalHeader();
          showToast("Study Arena match finished! XP & points awarded.");
        }
        renderArenaRoomView(container);
      } catch (err) {
        showToast(err.message);
      }
  };

  container.querySelector("#arena-prev-q")?.addEventListener("click", () => runControl("prev_question"));
  container.querySelector("#arena-next-q")?.addEventListener("click", () => runControl("next_question"));
  container.querySelectorAll("[data-jump-q]").forEach((btn) => {
    btn.addEventListener("click", () => runControl("jump_question", Number(btn.dataset.jumpQ)));
  });

  if (room.is_host) {
    container.querySelector("#arena-toggle-timer")?.addEventListener("click", () =>
      runControl(room.timer_paused ? "resume_timer" : "pause_timer")
    );
    container.querySelector("#arena-reset-timer")?.addEventListener("click", () => runControl("reset_timer"));
    container.querySelector("#arena-finish-game")?.addEventListener("click", () => runControl("finish_game"));
  }

  container.querySelector("#arena-participants-btn")?.addEventListener("click", () => {
    const panel = document.getElementById("arena-players-panel");
    panel?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    panel?.classList.add("is-highlighted");
    setTimeout(() => panel?.classList.remove("is-highlighted"), 900);
  });

  const loadInviteFriends = async () => {
    const listEl = document.getElementById("arena-invite-friends-list");
    if (!listEl) return;
    try {
      const friendsRes = await api.getFriends();
      const friends = friendsRes.friends || [];
      const inRoomIds = new Set(players.map((p) => p.student_id));
      if (!friends.length) {
        listEl.innerHTML = `<div class="muted">No accepted friends yet. Add friends in the Friends tab or share room code <strong>${escapeHtml(room.room_code)}</strong>.</div>`;
        return;
      }
      listEl.innerHTML = friends
        .map(
          (f) => `
          <div class="list-item">
            <div>
              <strong>${escapeHtml(f.display_name)}</strong>
              <span class="muted">@${escapeHtml(f.username)} · ${f.total_xp} XP</span>
            </div>
            ${
              inRoomIds.has(f.id)
                ? `<span class="badge badge-success">In Room</span>`
                : `<button type="button" class="btn btn-primary btn-sm send-arena-invite-btn" data-friend-id="${f.id}">Invite</button>`
            }
          </div>
        `
        )
        .join("");

      listEl.querySelectorAll(".send-arena-invite-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          btn.disabled = true;
          try {
            await api.inviteToArenaRoom(room.room_code, Number(btn.dataset.friendId));
            btn.textContent = "Invited ✓";
            showToast("Invite sent!");
          } catch (err) {
            btn.disabled = false;
            showToast(err.message);
          }
        });
      });
    } catch {
      listEl.innerHTML = `<div class="muted">Could not load friends list.</div>`;
    }
  };

  container.querySelector("#arena-invite-toggle")?.addEventListener("click", () => {
    state.arenaShowInvitePanel = !state.arenaShowInvitePanel;
    const drawer = document.getElementById("arena-invite-drawer");
    drawer?.classList.toggle("hidden", !state.arenaShowInvitePanel);
    if (state.arenaShowInvitePanel) loadInviteFriends();
  });

  container.querySelector("#arena-close-invite")?.addEventListener("click", () => {
    state.arenaShowInvitePanel = false;
    document.getElementById("arena-invite-drawer")?.classList.add("hidden");
  });

  if (state.arenaShowInvitePanel) loadInviteFriends();
}

async function renderArena(container) {
  if (state.arenaRoomCode) {
    try {
      const res = await api.getArenaRoom(state.arenaRoomCode);
      state.arenaRoomState = res.room;
      renderArenaRoomView(container);
      connectArenaRealtime(state.arenaRoomCode, container);
      return;
    } catch {
      state.arenaRoomCode = null;
      state.arenaRoomState = null;
      cleanupArenaConnections();
    }
  }

  cleanupArenaConnections();
  const [weakData, friendsData, roomsData] = await Promise.all([
    api.getWeakTopics(),
    api.getFriends().catch(() => ({ friends: [] })),
    api.listArenaRooms().catch(() => ({ rooms: [], invites: [] })),
  ]);
  const friends = friendsData.friends || [];
  const rooms = roomsData.rooms || [];
  const invites = roomsData.invites || [];
  const defaultTopic = state.arenaDefaultTopic || weakData.weak_topics[0]?.topic_tag || "Python Fundamentals";
  const selectedFriend = friends.find((f) => f.id === state.arenaChallengedFriendId) || null;

  container.innerHTML = `
    <div class="grid-2" style="margin-bottom:18px;">
      <div class="card">
        <h2>Create Study Arena Room</h2>
        <p class="muted">Launch a live 3-column multiplayer quiz room. Earn <strong>20+ points &amp; 25 XP</strong> per correct answer (+accuracy bonus).</p>
        ${
          selectedFriend
            ? `<div class="arena-vs-banner">
                <div>
                  <strong>Inviting ${escapeHtml(selectedFriend.display_name)} (@${escapeHtml(selectedFriend.username)})</strong>
                  <div class="muted">They will receive an invite as soon as the room opens.</div>
                </div>
                <button type="button" id="clear-arena-friend" class="btn btn-secondary btn-sm">Solo Mode</button>
              </div>`
            : ""
        }
        ${
          weakData.weak_topics.length
            ? `<div class="form-row" style="align-items:center;">
                <span class="muted">Weak topic quick-picks:</span>
                ${weakData.weak_topics
                  .map((w) => `<button type="button" class="btn btn-secondary btn-sm quick-arena-topic" data-topic="${escapeHtml(w.topic_tag)}">${escapeHtml(w.topic_tag)} (${w.avg_accuracy}%)</button>`)
                  .join("")}
              </div>`
            : ""
        }
        <form id="arena-form" class="form-row">
          <input id="arena-topic" type="text" value="${escapeHtml(defaultTopic)}" placeholder="Challenge topic" required style="flex:2;min-width:190px;" />
          <select id="arena-level">
            <option value="Beginner">Beginner</option>
            <option value="Intermediate">Intermediate</option>
            <option value="Advanced">Advanced</option>
          </select>
          <select id="arena-count" title="Questions">
            <option value="3">3 Questions</option>
            <option value="5" selected>5 Questions</option>
            <option value="7">7 Questions</option>
          </select>
          <select id="arena-timer" title="Timer per question">
            <option value="20">20s / Q</option>
            <option value="30" selected>30s / Q</option>
            <option value="45">45s / Q</option>
          </select>
          <select id="arena-friend-select" title="Invite an accepted friend">
            <option value="">Solo / Share Code</option>
            ${friends
              .map(
                (f) => `<option value="${f.id}" ${f.id === state.arenaChallengedFriendId ? "selected" : ""}>Invite ${escapeHtml(f.display_name)} (@${escapeHtml(f.username)})</option>`
              )
              .join("")}
          </select>
          <button type="submit" id="arena-launch-btn" class="btn btn-primary">Launch Room</button>
        </form>
        <div id="arena-create-error"></div>
      </div>

      <div class="card">
        <h2>Join a Room</h2>
        <p class="muted">Enter a 6-character room code from a friend to join their live Study Arena session.</p>
        <form id="arena-join-form" class="form-row">
          <input id="arena-join-code" type="text" maxlength="10" placeholder="Enter room code (e.g. AB3K9P)" required style="flex:1;text-transform:uppercase;" />
          <button type="submit" class="btn btn-primary">Join Room</button>
        </form>

        ${
          invites.length
            ? `<div style="margin-top:16px;">
                <span class="dash-section-kicker">PENDING INVITES</span>
                <div class="list-stack" style="margin-top:8px;">
                  ${invites
                    .map(
                      (inv) => `
                      <div class="list-item">
                        <div>
                          <strong>${escapeHtml(inv.topic_tag)}</strong>
                          <div class="muted">From ${escapeHtml(inv.sender_name)} · Code #${escapeHtml(inv.room_code)}</div>
                        </div>
                        <button type="button" class="btn btn-primary btn-sm accept-arena-invite" data-code="${escapeHtml(inv.room_code)}">Join</button>
                      </div>
                    `
                    )
                    .join("")}
                </div>
              </div>`
            : ""
        }
      </div>
    </div>

    ${
      rooms.length
        ? `<div class="card">
            <h3>Your Recent Arena Rooms</h3>
            <div class="list-stack" style="margin-top:10px;">
              ${rooms
                .map(
                  (r) => `
                  <div class="list-item">
                    <div>
                      <strong>${escapeHtml(r.topic_tag)}</strong>
                      <span class="badge ${r.status === "active" ? "badge-purple" : "badge-success"}" style="margin-left:6px;">${escapeHtml(r.status)}</span>
                      <div class="muted">Room #${escapeHtml(r.room_code)} · Host: ${escapeHtml(r.host_name)} · ${r.player_count} ${r.player_count === 1 ? "player" : "players"}</div>
                    </div>
                    <button type="button" class="btn btn-secondary btn-sm open-arena-room" data-code="${escapeHtml(r.room_code)}">
                      ${r.status === "active" ? "Enter Room" : "View Results"}
                    </button>
                  </div>
                `
                )
                .join("")}
            </div>
          </div>`
        : ""
    }
  `;

  container.querySelector("#clear-arena-friend")?.addEventListener("click", () => {
    state.arenaChallengedFriendId = null;
    renderArena(container);
  });

  container.querySelector("#arena-friend-select")?.addEventListener("change", (e) => {
    state.arenaChallengedFriendId = e.target.value ? Number(e.target.value) : null;
  });

  container.querySelectorAll(".quick-arena-topic").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.getElementById("arena-topic").value = btn.dataset.topic;
    });
  });

  const launchArenaRoom = async (allowOffline = false) => {
    const launchBtn = document.getElementById("arena-launch-btn");
    const errSlot = document.getElementById("arena-create-error");
    if (errSlot) errSlot.innerHTML = "";
    launchBtn.disabled = true;
    launchBtn.textContent = "Creating Room...";
    try {
      const topicTag = document.getElementById("arena-topic").value.trim();
      const level = document.getElementById("arena-level").value;
      const count = Number(document.getElementById("arena-count").value) || 5;
      const timerSeconds = Number(document.getElementById("arena-timer").value) || 30;
      const friendId = document.getElementById("arena-friend-select").value;
      state.arenaChallengedFriendId = friendId ? Number(friendId) : null;
      state.arenaDefaultTopic = topicTag;

      const res = await api.createArenaRoom({
        topic_tag: topicTag,
        level,
        count,
        timer_seconds: timerSeconds,
        invited_friend_ids: friendId ? [Number(friendId)] : [],
        allow_offline_fallback: allowOffline,
      });
      state.arenaRoomCode = res.room.room_code;
      state.arenaRoomState = res.room;
      renderArenaRoomView(container);
      connectArenaRealtime(state.arenaRoomCode, container);
    } catch (err) {
      launchBtn.disabled = false;
      launchBtn.textContent = "Launch Room";
      if (errSlot) {
        errSlot.innerHTML = renderErrorBox(err, { offlineId: "arena-offline-btn" });
        errSlot.querySelector("#arena-offline-btn")?.addEventListener("click", () => launchArenaRoom(true));
      } else {
        showToast(err.message);
      }
    }
  };

  container.querySelector("#arena-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    await launchArenaRoom(false);
  });

  const joinRoomByCode = async (code) => {
    const cleaned = code.trim().toUpperCase();
    if (!cleaned) return;
    try {
      const res = await api.joinArenaRoom(cleaned);
      state.arenaRoomCode = res.room.room_code;
      state.arenaRoomState = res.room;
      renderArenaRoomView(container);
      connectArenaRealtime(state.arenaRoomCode, container);
    } catch (err) {
      showToast(err.message);
    }
  };

  container.querySelector("#arena-join-form").addEventListener("submit", (e) => {
    e.preventDefault();
    joinRoomByCode(document.getElementById("arena-join-code").value);
  });

  container.querySelectorAll(".accept-arena-invite").forEach((btn) => {
    btn.addEventListener("click", () => joinRoomByCode(btn.dataset.code));
  });

  container.querySelectorAll(".open-arena-room").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const res = await api.getArenaRoom(btn.dataset.code);
        state.arenaRoomCode = res.room.room_code;
        state.arenaRoomState = res.room;
        renderArenaRoomView(container);
        connectArenaRealtime(state.arenaRoomCode, container);
      } catch (err) {
        showToast(err.message);
      }
    });
  });
}

async function renderFriends(container) {
  container.innerHTML = `<div class="card"><p class="muted">Loading friends, requests, and leaderboard...</p></div>`;

  const [friendsData, reqData, boardData] = await Promise.all([
    api.getFriends(),
    api.getFriendRequests(),
    api.getFriendsLeaderboard(state.friendsLeaderboardTimeframe),
  ]);

  const friends = friendsData.friends || [];
  const incoming = reqData.incoming || [];
  const outgoing = reqData.outgoing || [];
  const searchResults = state.friendSearchResults;

  const initials = (name) =>
    String(name || "?")
      .trim()
      .split(/\s+/)
      .slice(0, 2)
      .map((part) => part[0]?.toUpperCase() || "")
      .join("") || "?";

  container.innerHTML = `
    <div class="card" style="margin-bottom:18px;">
      <div class="card-header">
        <div>
          <h3>Find Students</h3>
          <p class="muted" style="margin-top:2px;">Search registered students by username to send a friend request.</p>
        </div>
      </div>
      <form id="friend-search-form" class="form-row" style="margin-top:10px;">
        <input id="friend-search-input" type="text" value="${escapeHtml(state.friendSearchQuery)}" placeholder="Search by username (e.g. maya_patel)" style="flex:1;min-width:220px;" />
        <button id="friend-search-btn" type="submit" class="btn btn-primary">Search</button>
        ${state.friendSearchQuery ? `<button id="friend-search-clear" type="button" class="btn btn-secondary">Clear</button>` : ""}
      </form>
      <div id="friend-search-status" class="muted" style="margin-top:8px;"></div>
      ${
        searchResults !== null
          ? `<div class="list-stack" style="margin-top:12px;">
              ${
                searchResults.length === 0
                  ? `<div class="muted">No registered students matched "${escapeHtml(state.friendSearchQuery)}".</div>`
                  : searchResults
                      .map((u) => {
                        let actionHtml = `<button class="btn btn-primary btn-sm send-friend-req-btn" data-id="${u.id}">Add Friend</button>`;
                        if (u.relationship === "friends") {
                          actionHtml = `
                            <span class="badge badge-success">Friends</span>
                            <button class="btn btn-primary btn-sm challenge-friend-btn" data-id="${u.id}">Challenge in Arena</button>
                          `;
                        } else if (u.relationship === "outgoing_pending") {
                          actionHtml = `
                            <span class="badge badge-purple">Pending</span>
                            <button class="btn btn-secondary btn-sm cancel-req-btn" data-req-id="${u.request_id}">Cancel Request</button>
                          `;
                        } else if (u.relationship === "incoming_pending") {
                          actionHtml = `
                            <button class="btn btn-primary btn-sm accept-req-btn" data-req-id="${u.request_id}">Accept</button>
                            <button class="btn btn-secondary btn-sm reject-req-btn" data-req-id="${u.request_id}">Reject</button>
                          `;
                        }
                        return `
                          <div class="friend-card">
                            <div class="friend-meta">
                              <div class="friend-avatar">${escapeHtml(initials(u.display_name))}</div>
                              <div>
                                <div><strong>${escapeHtml(u.display_name)}</strong> <span class="muted">@${escapeHtml(u.username)}</span></div>
                                <div class="muted">${u.total_xp} XP · ${u.total_points} pts</div>
                              </div>
                            </div>
                            <div class="friend-actions">${actionHtml}</div>
                          </div>
                        `;
                      })
                      .join("")
              }
            </div>`
          : ""
      }
    </div>

    <div class="grid-2" style="margin-bottom:18px;">
      <div class="card">
        <div class="card-header">
          <h3>Incoming Requests</h3>
          <span class="badge badge-purple">${incoming.length}</span>
        </div>
        <div class="list-stack">
          ${
            incoming.length === 0
              ? `<div class="muted">No incoming friend requests right now.</div>`
              : incoming
                  .map(
                    (req) => `
                  <div class="friend-card">
                    <div class="friend-meta">
                      <div class="friend-avatar">${escapeHtml(initials(req.student.display_name))}</div>
                      <div>
                        <div><strong>${escapeHtml(req.student.display_name)}</strong></div>
                        <div class="muted">@${escapeHtml(req.student.username)} · ${req.student.total_xp} XP</div>
                      </div>
                    </div>
                    <div class="friend-actions">
                      <button class="btn btn-primary btn-sm accept-req-btn" data-req-id="${req.request_id}">Accept</button>
                      <button class="btn btn-secondary btn-sm reject-req-btn" data-req-id="${req.request_id}">Reject</button>
                    </div>
                  </div>
                `
                  )
                  .join("")
          }
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3>Outgoing Requests</h3>
          <span class="badge badge-purple">${outgoing.length}</span>
        </div>
        <div class="list-stack">
          ${
            outgoing.length === 0
              ? `<div class="muted">No pending outgoing requests.</div>`
              : outgoing
                  .map(
                    (req) => `
                  <div class="friend-card">
                    <div class="friend-meta">
                      <div class="friend-avatar">${escapeHtml(initials(req.student.display_name))}</div>
                      <div>
                        <div><strong>${escapeHtml(req.student.display_name)}</strong></div>
                        <div class="muted">@${escapeHtml(req.student.username)} · ${req.student.total_xp} XP</div>
                      </div>
                    </div>
                    <div class="friend-actions">
                      <button class="btn btn-secondary btn-sm cancel-req-btn" data-req-id="${req.request_id}">Cancel</button>
                    </div>
                  </div>
                `
                  )
                  .join("")
          }
        </div>
      </div>
    </div>

    <div class="card" style="margin-bottom:18px;">
      <div class="card-header">
        <div>
          <h3>Your Friends (${friends.length})</h3>
          <p class="muted" style="margin-top:2px;">Compare XP, check rankings, or challenge a friend in Study Arena.</p>
        </div>
      </div>
      <div class="list-stack">
        ${
          friends.length === 0
            ? `<div class="muted">You haven't added any friends yet. Search by username above to connect!</div>`
            : friends
                .map(
                  (f) => `
                <div class="friend-card">
                  <div class="friend-meta">
                    <div class="friend-avatar">${escapeHtml(initials(f.display_name))}</div>
                    <div>
                      <div>
                        <strong>${escapeHtml(f.display_name)}</strong>
                        <span class="muted">@${escapeHtml(f.username)}</span>
                        ${f.is_demo ? '<span class="badge badge-warning">Demo</span>' : ""}
                      </div>
                      <div class="muted">${f.total_xp} XP · Global Rank #${f.global_rank ?? "-"} · Friends Rank #${f.friends_rank ?? "-"}</div>
                    </div>
                  </div>
                  <div class="friend-actions">
                    <button class="btn btn-primary btn-sm challenge-friend-btn" data-id="${f.id}">Challenge in Arena</button>
                    <button class="btn btn-sm btn-danger-soft remove-friend-btn" data-id="${f.id}" data-name="${escapeHtml(f.display_name)}">Remove</button>
                  </div>
                </div>
              `
                )
                .join("")
        }
      </div>
    </div>

    <div class="card">
      <div class="card-header">
        <div>
          <h3>Friends Leaderboard</h3>
          <p class="muted" style="margin-top:2px;">Rankings among you and your accepted friends.</p>
        </div>
        <div class="pill-group">
          <button class="pill-btn ${state.friendsLeaderboardTimeframe === "all" ? "active" : ""}" data-friends-tf="all">All-Time</button>
          <button class="pill-btn ${state.friendsLeaderboardTimeframe === "weekly" ? "active" : ""}" data-friends-tf="weekly">Weekly</button>
        </div>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Rank</th>
              <th>Student</th>
              <th>Quizzes</th>
              <th>Lessons</th>
              <th>Arena</th>
              <th>Total XP</th>
            </tr>
          </thead>
          <tbody>
            ${
              boardData.entries.length === 0
                ? `<tr><td colspan="6" class="muted">No leaderboard entries yet.</td></tr>`
                : boardData.entries
                    .map(
                      (e) => `
                    <tr class="${e.is_current ? "current-row" : ""}">
                      <td>#${e.rank}</td>
                      <td>
                        ${escapeHtml(e.display_name)} <span class="muted">@${escapeHtml(e.username)}</span>
                        ${e.is_current ? '<span class="badge badge-purple">You</span>' : ""}
                        ${e.is_demo ? '<span class="badge badge-warning">Demo</span>' : ""}
                      </td>
                      <td>${e.quiz_points}</td>
                      <td>${e.lesson_points}</td>
                      <td>${e.arena_points}</td>
                      <td><strong>${e.total_xp} XP</strong></td>
                    </tr>
                  `
                    )
                    .join("")
            }
          </tbody>
        </table>
      </div>
    </div>
  `;

  const runSearch = async (query) => {
    const statusEl = container.querySelector("#friend-search-status");
    const searchBtn = container.querySelector("#friend-search-btn");
    state.friendSearchQuery = query;
    if (!query) {
      state.friendSearchResults = null;
      renderFriends(container);
      return;
    }
    searchBtn.disabled = true;
    searchBtn.textContent = "Searching...";
    statusEl.textContent = "";
    try {
      const res = await api.searchFriends(query);
      state.friendSearchResults = res.students || [];
      renderFriends(container);
    } catch (err) {
      statusEl.textContent = err.message;
      searchBtn.disabled = false;
      searchBtn.textContent = "Search";
    }
  };

  container.querySelector("#friend-search-form").addEventListener("submit", (e) => {
    e.preventDefault();
    runSearch(document.getElementById("friend-search-input").value.trim());
  });

  const clearSearchBtn = container.querySelector("#friend-search-clear");
  if (clearSearchBtn) {
    clearSearchBtn.addEventListener("click", () => runSearch(""));
  }

  container.querySelectorAll(".send-friend-req-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await api.sendFriendRequest(Number(btn.dataset.id));
        showToast("Friend request sent!");
        if (state.friendSearchQuery) {
          const res = await api.searchFriends(state.friendSearchQuery);
          state.friendSearchResults = res.students || [];
        }
        await refreshGlobalHeader();
        renderFriends(container);
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  container.querySelectorAll(".accept-req-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await api.acceptFriendRequest(Number(btn.dataset.reqId));
        showToast("Friend request accepted!");
        if (state.friendSearchQuery) {
          const res = await api.searchFriends(state.friendSearchQuery);
          state.friendSearchResults = res.students || [];
        }
        await refreshGlobalHeader();
        renderFriends(container);
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  container.querySelectorAll(".reject-req-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await api.rejectFriendRequest(Number(btn.dataset.reqId));
        showToast("Friend request rejected.");
        if (state.friendSearchQuery) {
          const res = await api.searchFriends(state.friendSearchQuery);
          state.friendSearchResults = res.students || [];
        }
        await refreshGlobalHeader();
        renderFriends(container);
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  container.querySelectorAll(".cancel-req-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await api.cancelFriendRequest(Number(btn.dataset.reqId));
        showToast("Friend request cancelled.");
        if (state.friendSearchQuery) {
          const res = await api.searchFriends(state.friendSearchQuery);
          state.friendSearchResults = res.students || [];
        }
        await refreshGlobalHeader();
        renderFriends(container);
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  container.querySelectorAll(".remove-friend-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await api.removeFriend(Number(btn.dataset.id));
        showToast(`Removed ${btn.dataset.name} from friends.`);
        if (state.arenaChallengedFriendId === Number(btn.dataset.id)) {
          state.arenaChallengedFriendId = null;
        }
        if (state.friendSearchQuery) {
          const res = await api.searchFriends(state.friendSearchQuery);
          state.friendSearchResults = res.students || [];
        }
        await refreshGlobalHeader();
        renderFriends(container);
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  container.querySelectorAll(".challenge-friend-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.arenaChallengedFriendId = Number(btn.dataset.id);
      state.practiceTab = "multiplayer";
      setView("practice");
    });
  });

  container.querySelectorAll("[data-friends-tf]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.friendsLeaderboardTimeframe = btn.dataset.friendsTf;
      renderFriends(container);
    });
  });
}

async function renderLeaderboard(container) {
  const board = await api.getLeaderboard(state.leaderboardTimeframe, state.leaderboardScope);
  const me = board.current_student;

  container.innerHTML = `
    <div class="filter-bar">
      <div class="pill-group">
        <button class="pill-btn ${state.leaderboardTimeframe === "all" ? "active" : ""}" data-tf="all">All-Time</button>
        <button class="pill-btn ${state.leaderboardTimeframe === "weekly" ? "active" : ""}" data-tf="weekly">Weekly</button>
      </div>
      <div class="pill-group">
        <button class="pill-btn ${state.leaderboardScope === "global" ? "active" : ""}" data-sc="global">All Students</button>
        <button class="pill-btn ${state.leaderboardScope === "friends" ? "active" : ""}" data-sc="friends">Friends</button>
      </div>
    </div>

    ${
      me
        ? `
      <div class="card" style="margin-bottom:18px;background:var(--surface-soft);border-color:var(--primary);">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
          <div>
            <strong>Your Current Standing: Rank #${me.rank}</strong>
            <div class="muted">@${escapeHtml(me.username)} · Quizzes: ${me.quiz_points} pts · Lessons: ${me.lesson_points} pts · Arena: ${me.arena_points} pts</div>
          </div>
          <div style="font-size:20px;font-weight:700;color:var(--primary);">${me.total_xp} XP (${me.total_points} pts)</div>
        </div>
      </div>
    `
        : ""
    }

    <div class="podium-grid">
      ${board.top_three
        .map(
          (entry) => `
        <div class="podium-card ${entry.rank === 1 ? "first" : ""}">
          <div class="podium-rank">#${entry.rank}</div>
          <div style="font-weight:700;font-size:15px;">
            ${escapeHtml(entry.display_name)}
            ${entry.is_current ? '<span class="badge badge-purple">You</span>' : ""}
            ${entry.is_demo ? '<span class="badge badge-warning">Demo</span>' : ""}
          </div>
          <div class="muted">@${escapeHtml(entry.username)}</div>
          <div class="stat-value" style="font-size:22px;margin-top:8px;">${entry.total_xp} XP</div>
          <div class="muted">${entry.total_points} points</div>
        </div>
      `
        )
        .join("")}
    </div>

    <div class="card">
      <h3>Rankings (${state.leaderboardTimeframe === "weekly" ? "Last 7 Days" : "All-Time"} · ${state.leaderboardScope === "friends" ? "Friends" : "Global"})</h3>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Rank</th>
              <th>Student</th>
              <th>Quizzes</th>
              <th>Lessons</th>
              <th>Arena</th>
              <th>Total Points</th>
              <th>Total XP</th>
            </tr>
          </thead>
          <tbody>
            ${board.entries
              .map(
                (e) => `
              <tr class="${e.is_current ? "current-row" : ""}">
                <td>#${e.rank}</td>
                <td>
                  ${escapeHtml(e.display_name)} <span class="muted">@${escapeHtml(e.username)}</span>
                  ${e.is_current ? '<span class="badge badge-purple">You</span>' : ""}
                  ${e.is_demo ? '<span class="badge badge-warning">Demo</span>' : ""}
                </td>
                <td>${e.quiz_points}</td>
                <td>${e.lesson_points}</td>
                <td>${e.arena_points}</td>
                <td>${e.total_points}</td>
                <td><strong>${e.total_xp} XP</strong></td>
              </tr>
            `
              )
              .join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;

  container.querySelectorAll("[data-tf]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.leaderboardTimeframe = btn.dataset.tf;
      renderLeaderboard(container);
    });
  });

  container.querySelectorAll("[data-sc]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.leaderboardScope = btn.dataset.sc;
      renderLeaderboard(container);
    });
  });
}

async function renderCurrentView() {
  const container = document.getElementById("view-container");
  container.innerHTML = renderSkeleton(4);
  try {
    if (state.view === "dashboard") {
      await renderDashboardView(container, { state, setView, refreshGlobalHeader });
    } else if (state.view === "tutor") {
      await renderTutorView(container, { state, refreshGlobalHeader });
    } else if (state.view === "vault") {
      await renderVaultView(container, { state, setView, refreshGlobalHeader });
    } else if (state.view === "summarizer") {
      await renderSummarizerView(container, { state, refreshGlobalHeader });
    } else if (state.view === "practice") {
      await renderPracticeArenaView(container, {
        state,
        setView,
        refreshGlobalHeader,
        renderArenaMultiplayer: renderArena,
      });
    } else if (state.view === "planner") {
      await renderRevisionPlannerView(container, { state, setView, refreshGlobalHeader });
    } else if (state.view === "flashcards") {
      await renderFlashcardsView(container, { state, refreshGlobalHeader });
    } else if (state.view === "analytics") {
      await renderAnalyticsView(container, { state, setView, refreshGlobalHeader });
    } else if (state.view === "friends") {
      await renderFriends(container);
    } else if (state.view === "leaderboard") {
      await renderLeaderboard(container);
    } else if (state.view === "admin_proctor") {
      await renderAdminProctorView(container, { state });
    } else if (state.view === "settings") {
      await renderSettingsView(container, { applyTheme, refreshGlobalHeader });
    }
  } catch (err) {
    container.innerHTML = renderErrorBox(err);
  }
}

document.querySelectorAll(".theme-btn").forEach((btn) => {
  btn.addEventListener("click", () => applyTheme(btn.dataset.themeChoice));
});

document.querySelectorAll(".nav-item[data-view]").forEach((btn) => {
  btn.addEventListener("click", () => setView(btn.dataset.view));
});

const mobileNavToggle = document.getElementById("mobile-nav-toggle");
const sidebarScrim = document.getElementById("sidebar-scrim");
function closeMobileNav() {
  document.body.classList.remove("mobile-nav-open");
  mobileNavToggle?.setAttribute("aria-expanded", "false");
}
mobileNavToggle?.addEventListener("click", () => {
  const open = document.body.classList.toggle("mobile-nav-open");
  mobileNavToggle.setAttribute("aria-expanded", String(open));
});
sidebarScrim?.addEventListener("click", closeMobileNav);
document.querySelectorAll(".nav-item").forEach((btn) => btn.addEventListener("click", closeMobileNav));

document.getElementById("refresh-btn").addEventListener("click", async () => {
  await refreshGlobalHeader();
  await renderCurrentView();
  showToast("Refreshed.");
});

document.getElementById("logout-btn").addEventListener("click", async () => {
  try {
    await api.logout();
  } finally {
    window.location.href = "/login";
  }
});

applyTheme();
refreshGlobalHeader().then(async () => {
  try {
    const active = await api.getActiveProctorSession();
    if (active?.session?.is_locked) {
      state.practiceTab = "quiz";
      setView("practice");
      return;
    }
  } catch {
    // Non-fatal
  }
  renderCurrentView();
});


const reducedMotionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
let activeGlowCard = null;
let pendingPointerEvent = null;
let pointerRafId = null;

function clearActiveGlowCard() {
  if (activeGlowCard) {
    activeGlowCard.classList.remove("is-pointer-active");
    activeGlowCard = null;
  }
}

document.addEventListener("pointermove", (event) => {
  if (reducedMotionQuery.matches || event.pointerType === "touch") return;
  pendingPointerEvent = event;
  if (pointerRafId !== null) return;

  pointerRafId = window.requestAnimationFrame(() => {
    pointerRafId = null;
    const ev = pendingPointerEvent;
    pendingPointerEvent = null;
    if (!ev) return;

    const card = ev.target?.closest?.(".dash-stat-card, .dash-panel, .card, .podium-card");
    if (!card) {
      clearActiveGlowCard();
      return;
    }

    if (activeGlowCard && activeGlowCard !== card) {
      activeGlowCard.classList.remove("is-pointer-active");
    }
    const rect = card.getBoundingClientRect();
    card.style.setProperty("--mouse-x", `${ev.clientX - rect.left}px`);
    card.style.setProperty("--mouse-y", `${ev.clientY - rect.top}px`);
    card.classList.add("is-pointer-active");
    activeGlowCard = card;
  });
});

document.addEventListener("pointerleave", clearActiveGlowCard);
window.addEventListener("blur", clearActiveGlowCard);

