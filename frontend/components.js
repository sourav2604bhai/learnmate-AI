import { api } from "./api.js";
import { LiveProctorEngine } from "./proctoring.js";

export function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export function showToast(message, tone = "default") {
  const container = document.getElementById("toast-container");
  if (!container) return;
  const el = document.createElement("div");
  el.className = `toast ${tone !== "default" ? `toast-${tone}` : ""}`;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => el.remove(), 3500);
}

export function renderSkeleton(lines = 3) {
  return `
    <div class="card skeleton-card" aria-busy="true">
      <div class="skeleton-line wide"></div>
      ${Array.from({ length: lines })
        .map((_, idx) => `<div class="skeleton-line ${idx % 2 === 0 ? "mid" : "short"}"></div>`)
        .join("")}
    </div>
  `;
}

export function renderEmptyState({ icon = "✦", title, subtitle, actionLabel = "", actionAttr = "" }) {
  return `
    <div class="dash-empty-state">
      <span>${escapeHtml(icon)}</span>
      <strong>${escapeHtml(title)}</strong>
      <p>${escapeHtml(subtitle)}</p>
      ${actionLabel ? `<button type="button" class="btn btn-primary btn-sm" ${actionAttr}>${escapeHtml(actionLabel)}</button>` : ""}
    </div>
  `;
}

export function renderAiSourceBadge(source) {
  if (source === "gemini") {
    return `<span class="badge badge-purple">✦ Gemini AI</span>`;
  }
  if (source === "local_offline_fallback") {
    return `<span class="badge badge-warning">Local Offline Mode (Not AI)</span>`;
  }
  if (source === "manual") {
    return `<span class="badge badge-success">Manual</span>`;
  }
  return `<span class="badge badge-purple">${escapeHtml(source || "System")}</span>`;
}

export function renderErrorBox(err, { retryId = "", offlineId = "" } = {}) {
  const isAiError = Boolean(err?.code);
  return `
    <div class="ai-error-box" role="alert">
      <div>
        <strong>${isAiError ? "AI Service Notice" : "Something went wrong"}</strong>
        <p>${escapeHtml(err?.message || "Unexpected error occurred.")}</p>
        ${err?.code === "gemini_not_configured" ? `<small class="muted">Set <code>GEMINI_API_KEY</code> in your server <code>.env</code> file to enable live Gemini responses.</small>` : ""}
      </div>
      <div class="ai-error-actions">
        ${retryId ? `<button type="button" id="${retryId}" class="btn btn-secondary btn-sm">Retry</button>` : ""}
        ${offlineId ? `<button type="button" id="${offlineId}" class="btn btn-secondary btn-sm">Use Local Offline Mode (Non-AI)</button>` : ""}
      </div>
    </div>
  `;
}

export function renderStatCard(title, value, subtitle, progressPct = null) {
  const bar =
    progressPct === null
      ? ""
      : `<div class="progress-track"><div class="progress-fill" style="width:${Math.min(100, Math.max(0, progressPct))}%"></div></div>`;
  return `
    <div class="card">
      <div class="muted">${escapeHtml(title)}</div>
      <div class="stat-value">${escapeHtml(value)}</div>
      <div class="muted">${escapeHtml(subtitle)}</div>
      ${bar}
    </div>
  `;
}

export function renderCircularProgress(pct, label = "Overall", sublabel = "") {
  const clamped = Math.min(100, Math.max(0, Number(pct) || 0));
  const r = 48;
  const circumference = 2 * Math.PI * r;
  const offset = circumference - (clamped / 100) * circumference;

  return `
    <div class="ring-wrap">
      <svg width="120" height="120" viewBox="0 0 120 120">
        <circle cx="60" cy="60" r="${r}" stroke="var(--ring-track)" stroke-width="10" fill="none" />
        <circle
          cx="60" cy="60" r="${r}"
          stroke="var(--primary)" stroke-width="10" fill="none"
          stroke-linecap="round"
          stroke-dasharray="${circumference.toFixed(2)}"
          stroke-dashoffset="${offset.toFixed(2)}"
        />
      </svg>
      <div class="ring-center">
        <div class="ring-pct">${clamped}%</div>
        <div class="ring-label">${escapeHtml(label)}</div>
      </div>
    </div>
    ${sublabel ? `<div class="muted">${escapeHtml(sublabel)}</div>` : ""}
  `;
}

export async function mountQuizRunner({
  container,
  topicTag,
  level = "Beginner",
  mode = "lesson_quiz",
  planId = null,
  moduleId = null,
  materialId = null,
  questionType = "mcq",
  timeLimitSeconds = 0,
  language = "en",
  challengedFriend = null,
  count = 3,
  allowOfflineFallback = false,
  proctored = false,
  resumeQuiz = null,
  resumeProctorSession = null,
  onComplete = null,
}) {
  if (typeof window.__learnmateActiveProctorCleanup === "function") {
    window.__learnmateActiveProctorCleanup();
  }
  container.innerHTML = `<div class="card"><p class="muted">Generating ${mode === "arena" ? "Study Arena challenge" : "practice quiz"} for <strong>${escapeHtml(topicTag || "your study notes")}</strong>...</p></div>`;

  let quiz = resumeQuiz;
  if (!quiz) {
    try {
      quiz = await api.generatePracticeQuiz({
        topic_tag: topicTag,
        level,
        count,
        question_type: questionType,
        mode,
        time_limit_seconds: timeLimitSeconds,
        plan_id: planId,
        module_id: moduleId,
        material_id: materialId,
        language,
        allow_offline_fallback: allowOfflineFallback,
      });
    } catch (err) {
      container.innerHTML = renderErrorBox(err, {
        retryId: "quiz-retry-btn",
        offlineId: "quiz-offline-btn",
      });
      container.querySelector("#quiz-retry-btn")?.addEventListener("click", () =>
        mountQuizRunner({
          container, topicTag, level, mode, planId, moduleId, materialId,
          questionType, timeLimitSeconds, language, challengedFriend, count,
          allowOfflineFallback: false, proctored, onComplete,
        })
      );
      container.querySelector("#quiz-offline-btn")?.addEventListener("click", () =>
        mountQuizRunner({
          container, topicTag, level, mode, planId, moduleId, materialId,
          questionType: "mcq", timeLimitSeconds, language, challengedFriend, count,
          allowOfflineFallback: true, proctored, onComplete,
        })
      );
      return;
    }
  }

  const answers = quiz.questions.map((q) => ({
    question_index: q.index,
    selected_index: null,
    text_answer: "",
  }));

  if (resumeProctorSession?.answers_draft?.length) {
    for (const draft of resumeProctorSession.answers_draft) {
      const target = answers.find((a) => a.question_index === draft.question_index);
      if (target) {
        target.selected_index = draft.selected_index ?? null;
        target.text_answer = draft.text_answer ?? "";
      }
    }
  }

  let proctorEngine = null;
  let proctorSession = resumeProctorSession || null;
  let autosaveTimerId = null;
  let autosaveDebounceId = null;
  let heartbeatTimerId = null;
  let startedAt = Date.now();
  let remainingSec =
    resumeProctorSession && Number(quiz.time_limit_seconds) > 0
      ? Number(resumeProctorSession.remaining_seconds ?? quiz.time_limit_seconds)
      : Number(quiz.time_limit_seconds) || 0;
  let elapsedSec = Number(resumeProctorSession?.elapsed_seconds || 0);
  let timerId = null;
  let confirmPending = false;
  let isQuizLocked = false;
  let isLockTransitioning = false;
  let isUnlockTransitioning = false;
  let latestProctorUi = {
    cameraConnected: false,
    faceCount: 0,
    faceStatus: "initializing",
    modelsReady: false,
    phoneModelReady: false,
  };
  let lastWarningBanner = "";

  const formatDuration = (sec) => {
    const s = Math.max(0, Math.floor(sec));
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
  };

  const stopTimer = () => {
    if (timerId) {
      clearInterval(timerId);
      timerId = null;
    }
    if (autosaveTimerId) {
      clearInterval(autosaveTimerId);
      autosaveTimerId = null;
    }
    if (autosaveDebounceId) {
      clearTimeout(autosaveDebounceId);
      autosaveDebounceId = null;
    }
    if (heartbeatTimerId) {
      clearInterval(heartbeatTimerId);
      heartbeatTimerId = null;
    }
  };

  const preventLockedKeyBypass = (e) => {
    if (!isQuizLocked) return;
    if (e.key === "Tab" || e.key === "Enter" || e.key === " " || e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
    }
  };

  const cleanupProctoring = () => {
    stopTimer();
    isQuizLocked = false;
    document.removeEventListener("keydown", preventLockedKeyBypass, true);
    setQuizInputsDisabled(false);
    if (proctorEngine) {
      proctorEngine.stop();
      proctorEngine = null;
    }
    if (document.fullscreenElement) {
      document.exitFullscreen?.().catch(() => {});
    }
    window.__learnmateActiveProctorCleanup = null;
  };

  window.__learnmateActiveProctorCleanup = cleanupProctoring;

  const saveDraftNow = async () => {
    if (!proctorSession) return;
    const statusNode = container.querySelector("#proctor-autosave-status");
    try {
      await api.autosaveProctorProgress(proctorSession.id, {
        answers,
        elapsed_seconds: elapsedSec,
        remaining_seconds: Number(quiz.time_limit_seconds) > 0 ? remainingSec : 0,
      });
      if (statusNode) statusNode.textContent = "Progress auto-saved";
    } catch {
      if (statusNode) statusNode.textContent = "Auto-save retrying...";
    }
  };

  const setQuizInputsDisabled = (disabled) => {
    container.querySelectorAll(".quiz-option, .quiz-text-input, #submit-quiz-btn").forEach((el) => {
      el.disabled = disabled;
    });
    const qArea = container.querySelector("#proctor-questions-area");
    if (qArea) qArea.inert = disabled;
    document.querySelectorAll(".sidebar, .topbar").forEach((el) => {
      el.inert = disabled;
    });
    document.querySelectorAll(".nav-item[data-view], .pill-btn[data-prac-tab]").forEach((nav) => {
      nav.disabled = disabled;
      nav.classList.toggle("proctor-nav-locked", disabled);
    });
  };

  const sendHeartbeatNow = async () => {
    if (!proctorSession || !isQuizLocked) return null;
    const isNormal =
      Boolean(latestProctorUi.cameraConnected) &&
      latestProctorUi.faceCount === 1 &&
      latestProctorUi.faceStatus === "ok" &&
      !latestProctorUi.phoneVisible &&
      !document.hidden;
    try {
      return await api.sendProctorHeartbeat(proctorSession.id, {
        normal_behavior: isNormal,
        camera_connected: Boolean(latestProctorUi.cameraConnected),
        face_count: Number(latestProctorUi.faceCount || 0),
        face_status: String(latestProctorUi.faceStatus || "initializing"),
        phone_visible: Boolean(latestProctorUi.phoneVisible),
        tab_visible: !document.hidden,
      });
    } catch {
      return null;
    }
  };

  const lockQuiz = async (reason, eventDetails = "") => {
    if (isQuizLocked || isLockTransitioning) return;
    isLockTransitioning = true;
    isQuizLocked = true;
    confirmPending = false;
    container.querySelector("#proctor-submit-guard")?.classList.add("hidden");

    try {
      document.addEventListener("keydown", preventLockedKeyBypass, true);
      setQuizInputsDisabled(true);
      await saveDraftNow();

      if (proctorSession && !proctorSession.is_locked) {
        const res = await api.lockProctorSession(proctorSession.id, {
          reason: reason || "Suspicious activity threshold reached.",
          details: eventDetails || reason || "",
        });
        proctorSession = res.session;
      }

      if (proctorEngine) {
        proctorEngine.setLocked(true);
      }
      if (!heartbeatTimerId) {
        heartbeatTimerId = setInterval(() => {
          sendHeartbeatNow();
        }, 1500);
      }

      const overlay = container.querySelector("#proctor-lock-overlay");
      if (overlay) {
        const reasonEl = overlay.querySelector("#proctor-lock-reason");
        const countEl = overlay.querySelector("#proctor-lock-count");
        if (reasonEl) reasonEl.textContent = reason || proctorSession?.lock_reason || "Repeated suspicious activity detected.";
        if (countEl) countEl.textContent = String(proctorSession?.suspicious_count ?? 15);
        overlay.classList.remove("hidden");
      }
      updateProctorPanelDom();
    } finally {
      isLockTransitioning = false;
    }
  };

  const unlockQuiz = async () => {
    if (!isQuizLocked || isUnlockTransitioning) return;
    isUnlockTransitioning = true;

    try {
      if (proctorSession && proctorSession.is_locked) {
        await sendHeartbeatNow();
        try {
          const res = await api.unlockProctorSession(proctorSession.id, {
            details: "Normal exam behavior restored for 10 continuous seconds.",
          });
          proctorSession = res.session;
        } catch {
          // Server has not yet confirmed 10s of continuous normal heartbeats; stay locked
          return;
        }
      }

      isQuizLocked = false;
      document.removeEventListener("keydown", preventLockedKeyBypass, true);
      if (heartbeatTimerId) {
        clearInterval(heartbeatTimerId);
        heartbeatTimerId = null;
      }
      if (proctorEngine) {
        proctorEngine.setLocked(false);
      }

      const overlay = container.querySelector("#proctor-lock-overlay");
      if (overlay) overlay.classList.add("hidden");

      setQuizInputsDisabled(false);
      lastWarningBanner = "";
      updateProctorPanelDom();
      showToast("Quiz unlocked — normal exam behavior confirmed.");
    } finally {
      isUnlockTransitioning = false;
    }
  };

  const scheduleDraftSave = () => {
    if (!proctorSession) return;
    if (autosaveDebounceId) clearTimeout(autosaveDebounceId);
    autosaveDebounceId = setTimeout(saveDraftNow, 700);
  };

  const updateProctorPanelDom = () => {
    const panel = container.querySelector("#proctor-floating-panel");
    if (!panel) return;
    const level = proctorSession?.warning_level || "green";
    const warnings = proctorSession?.warning_count || 0;
    const suspicious = proctorSession?.suspicious_count || 0;
    const score = proctorSession?.violation_score ?? 0;

    const topBadge = container.querySelector("#proctor-top-level-badge");
    if (topBadge) {
      topBadge.className = `proctor-level-pill level-${level}`;
      topBadge.textContent =
        level === "red"
          ? "Red · Repeated Suspicious Activity"
          : level === "yellow"
          ? "Yellow · Suspicious Activity"
          : "Green · Normal Exam Conditions";
    }

    const camNode = panel.querySelector("#proctor-cam-status");
    if (camNode) {
      camNode.textContent = latestProctorUi.cameraConnected ? "Camera Connected" : "Camera Disconnected";
      camNode.className = `proctor-mini-badge ${latestProctorUi.cameraConnected ? "ok" : "bad"}`;
    }

    const faceNode = panel.querySelector("#proctor-face-status");
    if (faceNode) {
      const map = {
        ok: ["Face Visible (1)", "ok"],
        no_face: ["No Face Detected", "bad"],
        multiple_faces: [`Multiple Faces (${latestProctorUi.faceCount})`, "bad"],
        looking_away: ["Looking Away", "warn"],
        blocked: ["Camera Blocked", "bad"],
        initializing: ["Initializing AI...", "warn"],
      };
      const [label, cls] = map[latestProctorUi.faceStatus] || ["Checking...", "warn"];
      faceNode.textContent = label;
      faceNode.className = `proctor-mini-badge ${cls}`;
    }

    const phoneNode = panel.querySelector("#proctor-phone-status");
    if (phoneNode) {
      if (latestProctorUi.phoneVisible) {
        phoneNode.textContent = "Phone Detected!";
        phoneNode.className = "proctor-mini-badge bad";
      } else if (latestProctorUi.phoneModelReady) {
        phoneNode.textContent = "Phone AI: Clear";
        phoneNode.className = "proctor-mini-badge ok";
      } else if (latestProctorUi.phoneModelError) {
        phoneNode.textContent = "Phone AI: Unavailable";
        phoneNode.className = "proctor-mini-badge bad";
      } else {
        phoneNode.textContent = "Phone AI: Loading...";
        phoneNode.className = "proctor-mini-badge warn";
      }
    }

    const warnNode = panel.querySelector("#proctor-warning-count");
    if (warnNode) warnNode.textContent = String(warnings);
    const suspNode = panel.querySelector("#proctor-suspicious-count");
    if (suspNode) suspNode.textContent = String(suspicious);
    const scoreNode = panel.querySelector("#proctor-violation-score");
    if (scoreNode) scoreNode.textContent = `${score}`;

    const bannerNode = container.querySelector("#proctor-alert-banner");
    if (bannerNode) {
      if (lastWarningBanner) {
        bannerNode.textContent = lastWarningBanner;
        bannerNode.classList.remove("hidden");
      } else {
        bannerNode.classList.add("hidden");
      }
    }
  };

  const submitNow = async (autoTimedOut = false) => {
    if (isQuizLocked) {
      showToast("Quiz is currently locked. Return to normal exam behavior to unlock.");
      return;
    }
    if (!autoTimedOut) {
      const missing = quiz.questions.some((q, idx) =>
        q.question_type === "mcq"
          ? answers[idx].selected_index === null
          : !answers[idx].text_answer.trim()
      );
      if (missing) {
        showToast("Please answer all questions before submitting.");
        return;
      }
      if (proctored && !confirmPending) {
        confirmPending = true;
        const guard = container.querySelector("#proctor-submit-guard");
        if (guard) guard.classList.remove("hidden");
        return;
      }
    }

    stopTimer();
    const submitBtn = container.querySelector("#submit-quiz-btn");
    if (submitBtn) {
      if (submitBtn.disabled) return;
      submitBtn.disabled = true;
      submitBtn.textContent = "Grading...";
    }

    let res;
    try {
      const durationSec = Math.max(1, Math.round((Date.now() - startedAt) / 1000));
      res = await api.submitPracticeQuiz({
        quiz_id: quiz.quiz_id,
        plan_id: planId,
        module_id: moduleId,
        topic_tag: quiz.topic_tag,
        mode,
        challenged_friend_id: challengedFriend?.id ?? null,
        duration_seconds: durationSec,
        answers,
      });
    } catch (err) {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = "Submit Answers";
      }
      confirmPending = false;
      showToast(err.message || "Failed to submit quiz.");
      return;
    }

    let completedSession = proctorSession;
    if (proctorSession) {
      try {
        const doneRes = await api.completeProctorSession(proctorSession.id, {
          attempt_id: res.attempt_id,
          status: "completed",
        });
        completedSession = doneRes.session;
      } catch {
        // Non-fatal if session completion fails after quiz submission
      }
    }
    cleanupProctoring();

    const challengeBanner = res.challenged_friend
      ? `
        <div class="arena-vs-banner">
          <div>
            <strong>Study Arena Match vs. ${escapeHtml(res.challenged_friend.display_name)} (@${escapeHtml(res.challenged_friend.username)})</strong>
            <div class="muted">You scored ${res.score}/${res.total} (${res.accuracy}%) and earned +${res.xp_earned} XP!</div>
          </div>
          <span class="badge badge-purple">Friend XP: ${res.challenged_friend.total_xp} XP</span>
        </div>
      `
      : "";

    const plannerBanner = res.practice_task_completed
      ? `
        <div class="arena-vs-banner" style="border-color:var(--success);background:var(--success-bg);">
          <div>
            <strong style="color:var(--success);">Weak-Topic Practice Task Completed!</strong>
            <div class="muted">Scored ${res.accuracy}% on ${escapeHtml(quiz.topic_tag)}${res.planner_xp_earned ? ` (+${res.planner_xp_earned} Planner XP)` : ""}.</div>
          </div>
          <span class="badge badge-success">Completed</span>
        </div>
      `
      : "";

    const proctorSummaryBanner = completedSession
      ? `
        <div class="arena-vs-banner" style="border-color:${completedSession.flagged ? "var(--warning)" : "var(--success)"};">
          <div>
            <strong>Proctoring Report · Violation Score: ${completedSession.violation_score}</strong>
            <div class="muted">
              Warnings: ${completedSession.warning_count} · Suspicious Events: ${completedSession.suspicious_count} ·
              Status: ${completedSession.flagged ? "Flagged for human review (not an automatic penalty)" : "Normal exam conditions"}
            </div>
          </div>
          <span class="badge ${completedSession.flagged ? "badge-warning" : "badge-success"}">
            ${completedSession.flagged ? "Needs Review" : "Verified"}
          </span>
        </div>
      `
      : "";

    container.innerHTML = `
      <div class="card">
        ${challengeBanner}
        ${plannerBanner}
        ${proctorSummaryBanner}
        <div class="card-header">
          <h3>Results: ${res.score} / ${res.total} (${res.accuracy}%)</h3>
          ${renderAiSourceBadge(res.ai_source)}
        </div>
        <p class="muted">Earned <strong>+${res.points_earned} points</strong> and <strong>+${res.xp_earned} XP</strong>!</p>
        <div class="list-stack" style="margin-top:12px;">
          ${res.results
            .map(
              (item, idx) => `
            <div class="list-item" style="flex-direction:column;align-items:flex-start;gap:6px;">
              <div>
                <span class="badge ${item.is_correct ? "badge-success" : "badge-danger"}">
                  ${item.is_correct ? "Correct" : "Needs Review"}
                </span>
                <strong> Q${idx + 1}:</strong> ${escapeHtml(item.question)}
              </div>
              ${item.question_type !== "mcq" ? `<div class="muted"><strong>Your Answer:</strong> ${escapeHtml(item.student_answer || "(blank)")}</div>` : ""}
              ${item.expected_answer ? `<div class="muted"><strong>Expected:</strong> ${escapeHtml(item.expected_answer)}</div>` : ""}
              <div class="muted">${escapeHtml(item.explanation)}</div>
              ${item.source_reference ? `<span class="badge badge-purple">${escapeHtml(item.source_reference)}</span>` : ""}
            </div>
          `
            )
            .join("")}
        </div>
      </div>
    `;

    const totalXpToast = res.xp_earned + (res.planner_xp_earned || 0);
    showToast(`Quiz graded! +${totalXpToast} XP earned.`);
    if (onComplete) await onComplete(res);
  };

  const renderQuestionListHtml = () =>
    quiz.questions
      .map(
        (q, qIdx) => `
        <div class="list-item" style="flex-direction:column;align-items:stretch;gap:10px;">
          <div style="display:flex;justify-content:space-between;gap:8px;align-items:flex-start;">
            <div><strong>Q${qIdx + 1}.</strong> ${escapeHtml(q.question)}</div>
            ${q.source_reference ? `<span class="badge badge-purple">${escapeHtml(q.source_reference)}</span>` : ""}
          </div>
          ${
            q.question_type === "mcq"
              ? `<div>
                  ${q.options
                    .map(
                      (opt, oIdx) => `
                    <button type="button" class="quiz-option ${answers[qIdx].selected_index === oIdx ? "selected" : ""}" data-q="${qIdx}" data-o="${oIdx}">
                      <span class="option-text">${escapeHtml(opt)}</span>
                      <span class="answer-indicator" aria-hidden="true">
                        ${answers[qIdx].selected_index === oIdx ? "✓" : ""}
                      </span>
                    </button>
                  `
                    )
                    .join("")}
                </div>`
              : `<textarea class="quiz-text-input" data-q="${qIdx}" rows="${q.question_type === "descriptive" ? 4 : 2}" placeholder="Type your ${q.question_type.replace("_", " ")} answer...">${escapeHtml(answers[qIdx].text_answer)}</textarea>`
          }
        </div>
      `
      )
      .join("");

  const bindQuestionInputs = (root) => {
    root.querySelectorAll(".quiz-option").forEach((btn) => {
      btn.addEventListener("click", () => {
        const q = Number(btn.dataset.q);
        const o = Number(btn.dataset.o);
        answers[q].selected_index = o;
        confirmPending = false;
        container.querySelector("#proctor-submit-guard")?.classList.add("hidden");
        const qArea = container.querySelector("#proctor-questions-area");
        if (qArea) {
          qArea.innerHTML = renderQuestionListHtml();
          bindQuestionInputs(qArea);
        } else {
          renderSimpleQuiz();
        }
        scheduleDraftSave();
      });
    });

    root.querySelectorAll(".quiz-text-input").forEach((ta) => {
      ta.addEventListener("input", () => {
        const q = Number(ta.dataset.q);
        answers[q].text_answer = ta.value;
        confirmPending = false;
        container.querySelector("#proctor-submit-guard")?.classList.add("hidden");
        scheduleDraftSave();
      });
    });
  };

  const startTimers = () => {
    startedAt = Date.now();
    timerId = setInterval(() => {
      if (isQuizLocked) return;
      elapsedSec += 1;
      if (remainingSec > 0) {
        remainingSec -= 1;
      }
      const badge = container.querySelector("#practice-timer-badge");
      if (badge) {
        badge.textContent =
          Number(quiz.time_limit_seconds) > 0
            ? `⏱ ${formatDuration(remainingSec)}`
            : `⏱ ${formatDuration(elapsedSec)}`;
      }
      const panelTimer = container.querySelector("#proctor-panel-timer");
      if (panelTimer) {
        panelTimer.textContent =
          Number(quiz.time_limit_seconds) > 0
            ? formatDuration(remainingSec)
            : formatDuration(elapsedSec);
      }
      if (Number(quiz.time_limit_seconds) > 0 && remainingSec <= 0) {
        submitNow(true);
      }
    }, 1000);

    if (proctored) {
      autosaveTimerId = setInterval(() => {
        saveDraftNow();
      }, 8000);
    }
  };

  const renderSimpleQuiz = () => {
    container.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h3>${mode === "arena" ? "Study Arena Challenge" : "Practice Test"}: ${escapeHtml(quiz.topic_tag)}</h3>
            <div class="muted">${quiz.questions.length} question(s) · ${escapeHtml(quiz.question_type.toUpperCase())}</div>
          </div>
          <div style="display:flex;align-items:center;gap:8px;">
            ${remainingSec > 0 ? `<span id="practice-timer-badge" class="badge badge-warning">⏱ ${formatDuration(remainingSec)}</span>` : ""}
            ${renderAiSourceBadge(quiz.ai_source)}
          </div>
        </div>
        <div class="list-stack">${renderQuestionListHtml()}</div>
        <div class="form-row">
          <button id="submit-quiz-btn" class="btn btn-primary">Submit Answers</button>
        </div>
      </div>
    `;
    bindQuestionInputs(container);
    container.querySelector("#submit-quiz-btn")?.addEventListener("click", () => submitNow(false));
  };

  const mountProctoredQuiz = async () => {
    container.innerHTML = `
      <div class="proctor-exam-shell">
        <div class="card proctor-main-card">
          <div class="proctor-top-bar">
            <div>
              <h3>${escapeHtml(quiz.topic_tag)} · Proctored Quiz</h3>
              <div class="muted">${quiz.questions.length} question(s) · <span id="proctor-autosave-status">Auto-save ready</span></div>
            </div>
            <div class="proctor-top-metrics">
              <span id="proctor-top-level-badge" class="proctor-level-pill level-green">Green · Normal Exam Conditions</span>
              <span id="practice-timer-badge" class="badge badge-warning">
                ⏱ ${Number(quiz.time_limit_seconds) > 0 ? formatDuration(remainingSec) : "00:00"}
              </span>
              ${renderAiSourceBadge(quiz.ai_source)}
            </div>
          </div>

          <div id="proctor-alert-banner" class="proctor-alert-banner hidden" role="status" aria-live="polite"></div>

          <div id="proctor-questions-area" class="list-stack">${renderQuestionListHtml()}</div>

          <div id="proctor-submit-guard" class="proctor-submit-guard hidden">
            <span>Are you sure you want to submit? You cannot edit answers after submission.</span>
            <div style="display:flex;gap:8px;">
              <button type="button" id="proctor-confirm-submit-btn" class="btn btn-primary btn-sm">Confirm Submit</button>
              <button type="button" id="proctor-cancel-submit-btn" class="btn btn-secondary btn-sm">Continue Quiz</button>
            </div>
          </div>

          <div class="form-row" style="margin-top:14px;">
            <button id="submit-quiz-btn" class="btn btn-primary">Submit Answers</button>
          </div>
        </div>

        <aside id="proctor-floating-panel" class="card proctor-floating-panel">
          <div class="proctor-panel-head">
            <strong>Live AI Proctor</strong>
            <span id="proctor-panel-timer" class="muted">${Number(quiz.time_limit_seconds) > 0 ? formatDuration(remainingSec) : "00:00"}</span>
          </div>
          <div class="proctor-video-wrap">
            <video id="proctor-live-video" autoplay muted playsinline></video>
          </div>
          <div class="proctor-badges-col">
            <span id="proctor-cam-status" class="proctor-mini-badge ok">Camera Connected</span>
            <span id="proctor-face-status" class="proctor-mini-badge ok">Face Visible (1)</span>
            <span id="proctor-phone-status" class="proctor-mini-badge warn">Phone AI: Loading...</span>
          </div>
          <div class="proctor-counters-grid">
            <div><small class="muted">Warnings</small><strong id="proctor-warning-count">0</strong></div>
            <div><small class="muted">Suspicious</small><strong id="proctor-suspicious-count">0</strong></div>
            <div><small class="muted">Score</small><strong id="proctor-violation-score">0</strong></div>
          </div>
          <p class="muted" style="font-size:11px;margin:6px 0 0;">Live analysis only. No video is recorded or stored.</p>
        </aside>
      </div>

      <div id="proctor-lock-overlay" class="proctor-lock-overlay hidden" role="dialog" aria-modal="true" aria-labelledby="proctor-lock-title">
        <div class="proctor-lock-card">
          <div class="proctor-lock-icon">🔒</div>
          <h2 id="proctor-lock-title">Quiz Temporarily Locked</h2>
          <p class="proctor-lock-msg">
            Your quiz has been temporarily locked because suspicious activity was detected. Please return to normal exam behaviour. Your quiz will automatically resume once normal behaviour is detected.
          </p>
          <div class="proctor-lock-meta">
            <div><strong>Reason:</strong> <span id="proctor-lock-reason">Suspicious activity detected</span></div>
            <div><strong>Suspicious Activity Count:</strong> <span id="proctor-lock-count">15</span></div>
          </div>
          <div class="proctor-recovery-box">
            <div class="proctor-recovery-head">
              <span id="proctor-lock-recovery-text">Waiting for normal exam behaviour (0s / 10s)</span>
            </div>
            <div class="proctor-recovery-track">
              <div id="proctor-lock-recovery-bar" class="proctor-recovery-bar" style="width:0%"></div>
            </div>
          </div>
          <p class="muted" style="font-size:12px;margin:10px 0 0;">
            Keep your face centered, look at the screen, remove any phone, and stay on this tab. Your answers and timer are preserved.
          </p>
        </div>
      </div>
    `;

    const liveVideo = container.querySelector("#proctor-live-video");
    const qArea = container.querySelector("#proctor-questions-area");
    bindQuestionInputs(qArea);

    container.querySelector("#submit-quiz-btn")?.addEventListener("click", () => submitNow(false));
    container.querySelector("#proctor-confirm-submit-btn")?.addEventListener("click", () => {
      confirmPending = true;
      submitNow(false);
    });
    container.querySelector("#proctor-cancel-submit-btn")?.addEventListener("click", () => {
      confirmPending = false;
      container.querySelector("#proctor-submit-guard")?.classList.add("hidden");
    });

    await proctorEngine.attachVideoElement(liveVideo);
    proctorEngine.startExamMonitoring();
    updateProctorPanelDom();
    startTimers();

    if (proctorSession?.is_locked) {
      await lockQuiz(
        proctorSession.lock_reason || "Resumed locked exam session.",
        "Page refreshed while quiz was locked."
      );
    }
  };

  if (!proctored) {
    renderSimpleQuiz();
    if (remainingSec > 0) startTimers();
    return;
  }

  // Proctored Mode: Step 1 — Pre-Quiz Webcam Verification Gate
  container.innerHTML = `
    <div class="card proctor-verify-card">
      <div class="card-header">
        <div>
          <h3>Webcam Verification Required</h3>
          <p class="muted">Verify your webcam and ensure your face is clearly visible before starting <strong>${escapeHtml(quiz.topic_tag)}</strong>.</p>
        </div>
        <span class="badge badge-purple">Proctored Exam</span>
      </div>
      <div class="proctor-verify-grid">
        <div class="proctor-video-wrap verify-size">
          <video id="proctor-verify-video" autoplay muted playsinline></video>
        </div>
        <div class="proctor-verify-info">
          <div class="proctor-badges-col">
            <span id="verify-cam-badge" class="proctor-mini-badge warn">Camera: Waiting for permission</span>
            <span id="verify-face-badge" class="proctor-mini-badge warn">Face Detection: Waiting</span>
            <span id="verify-model-badge" class="proctor-mini-badge warn">AI Models: Loading...</span>
          </div>
          <p id="verify-error-text" class="muted" style="color:var(--danger);margin:8px 0;"></p>
          <ul class="proctor-checklist muted">
            <li>Keep your face centered and well-lit.</li>
            <li>No other people or mobile phones in view.</li>
            <li>Stay on this tab and avoid exiting fullscreen.</li>
            <li>Privacy: Live AI runs in-browser; video is never recorded or stored.</li>
          </ul>
          <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:10px;">
            <button type="button" id="verify-cam-btn" class="btn btn-secondary">Enable &amp; Verify Webcam</button>
            <button type="button" id="start-proctored-btn" class="btn btn-primary" disabled>Start Proctored Quiz</button>
            <button type="button" id="cancel-proctored-btn" class="btn btn-secondary">Cancel</button>
          </div>
        </div>
      </div>
    </div>
  `;

  const verifyCamBadge = container.querySelector("#verify-cam-badge");
  const verifyFaceBadge = container.querySelector("#verify-face-badge");
  const verifyModelBadge = container.querySelector("#verify-model-badge");
  const verifyErrorText = container.querySelector("#verify-error-text");
  const startProctoredBtn = container.querySelector("#start-proctored-btn");
  const verifyCamBtn = container.querySelector("#verify-cam-btn");

  const updateVerifyGate = (ui) => {
    latestProctorUi = ui;
    if (proctorEngine?.monitoringActive) {
      if (ui.cameraConnected && ui.faceStatus === "ok" && !ui.phoneVisible && lastWarningBanner) {
        lastWarningBanner = "";
      }
      updateProctorPanelDom();
      return;
    }
    if (verifyCamBadge) {
      verifyCamBadge.textContent = ui.cameraConnected ? "Camera: Connected" : "Camera: Disconnected";
      verifyCamBadge.className = `proctor-mini-badge ${ui.cameraConnected ? "ok" : "bad"}`;
    }
    if (verifyModelBadge) {
      verifyModelBadge.textContent = ui.modelsReady
        ? `AI Models: Ready${ui.phoneModelReady ? " (Face + Phone)" : " (Face)"}`
        : ui.modelError
        ? "AI Models: Error"
        : "AI Models: Loading...";
      verifyModelBadge.className = `proctor-mini-badge ${ui.modelsReady ? "ok" : ui.modelError ? "bad" : "warn"}`;
    }
    if (verifyFaceBadge) {
      if (ui.faceCount === 1 && ui.faceStatus !== "blocked") {
        verifyFaceBadge.textContent = "Face Detection: Verified (1 face)";
        verifyFaceBadge.className = "proctor-mini-badge ok";
      } else if (ui.faceCount > 1) {
        verifyFaceBadge.textContent = `Face Detection: Multiple faces (${ui.faceCount})`;
        verifyFaceBadge.className = "proctor-mini-badge bad";
      } else {
        verifyFaceBadge.textContent = "Face Detection: No face visible";
        verifyFaceBadge.className = "proctor-mini-badge warn";
      }
    }
    if (startProctoredBtn) {
      startProctoredBtn.disabled = !(ui.cameraConnected && ui.modelsReady && ui.faceCount === 1);
    }
  };

  const initVerification = async () => {
    if (verifyCamBtn) {
      verifyCamBtn.disabled = true;
      verifyCamBtn.textContent = "Starting Camera...";
    }
    if (verifyErrorText) verifyErrorText.textContent = "";
    if (proctorEngine) proctorEngine.stop();

    proctorEngine = new LiveProctorEngine({
      videoEl: container.querySelector("#proctor-verify-video"),
      onStateChange: updateVerifyGate,
      onCameraTechnicalIssue: (ev) => {
        lastWarningBanner = `${ev.message} (Technical camera issue — not counted as cheating)`;
        updateProctorPanelDom();
      },
      onRecoveryProgress: async ({ elapsedMs, requiredMs, readyToUnlock }) => {
        const textEl = container.querySelector("#proctor-lock-recovery-text");
        const barEl = container.querySelector("#proctor-lock-recovery-bar");
        const sec = Math.min(Math.round(requiredMs / 1000), Math.floor(elapsedMs / 1000));
        const reqSec = Math.round(requiredMs / 1000);
        const pct = Math.min(100, Math.round((elapsedMs / requiredMs) * 100));
        if (textEl) {
          textEl.textContent =
            elapsedMs > 0
              ? `Normal behaviour detected: ${sec}s / ${reqSec}s`
              : `Waiting for normal exam behaviour (0s / ${reqSec}s)`;
        }
        if (barEl) {
          barEl.style.width = `${pct}%`;
        }
        if (readyToUnlock && isQuizLocked && !isUnlockTransitioning) {
          await unlockQuiz();
        }
      },
      onViolation: async (ev) => {
        if (ev.isTechnicalIssue) {
          if (proctorSession) {
            api.logProctorEvent(proctorSession.id, {
              event_type: ev.event_type,
              duration_seconds: ev.duration_seconds,
              details: ev.details,
            }).catch(() => {});
          }
          return;
        }
        lastWarningBanner = ev.message;
        updateProctorPanelDom();
        if (!proctorSession) return;
        try {
          const res = await api.logProctorEvent(proctorSession.id, {
            event_type: ev.event_type,
            duration_seconds: ev.duration_seconds,
            details: ev.details,
          });
          proctorSession = res.session;
          updateProctorPanelDom();
          if (proctorSession.is_locked && !isQuizLocked) {
            await lockQuiz(proctorSession.lock_reason || ev.message, ev.details);
          }
        } catch {
          // Keep UI responsive if transient network error occurs
        }
      },
    });

    try {
      await proctorEngine.initCameraAndModels();
      if (verifyCamBtn) {
        verifyCamBtn.textContent = "Re-verify Webcam";
        verifyCamBtn.disabled = false;
      }
    } catch (err) {
      if (verifyCamBadge) {
        verifyCamBadge.textContent = "Camera: Unavailable";
        verifyCamBadge.className = "proctor-mini-badge bad";
      }
      if (verifyFaceBadge) {
        verifyFaceBadge.textContent = "Face Detection: Camera required";
        verifyFaceBadge.className = "proctor-mini-badge bad";
      }
      if (verifyModelBadge) {
        verifyModelBadge.textContent = "AI Models: Waiting for camera";
        verifyModelBadge.className = "proctor-mini-badge warn";
      }
      if (verifyErrorText) verifyErrorText.textContent = err.message || "Webcam verification failed.";
      if (verifyCamBtn) {
        verifyCamBtn.textContent = "Retry Webcam";
        verifyCamBtn.disabled = false;
      }
    }
  };

  verifyCamBtn?.addEventListener("click", initVerification);
  container.querySelector("#cancel-proctored-btn")?.addEventListener("click", () => {
    cleanupProctoring();
    container.innerHTML = "";
  });
  startProctoredBtn?.addEventListener("click", async () => {
    startProctoredBtn.disabled = true;
    startProctoredBtn.textContent = "Starting Exam...";
    try {
      const res = await api.startProctorSession({
        quiz_id: quiz.quiz_id,
        camera_verified: true,
      });
      proctorSession = res.session;
      document.documentElement.requestFullscreen?.().catch(() => {});
      await mountProctoredQuiz();
    } catch (err) {
      if (verifyErrorText) verifyErrorText.textContent = err.message || "Could not start proctoring session.";
      startProctoredBtn.disabled = false;
      startProctoredBtn.textContent = "Start Proctored Quiz";
    }
  });

  // Automatically prompt webcam verification when entering proctored gate
  initVerification();
}
