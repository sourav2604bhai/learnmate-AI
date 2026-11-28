import { api } from "./api.js";

export function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export function showToast(message) {
  const container = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => el.remove(), 3200);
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

export const ROBOT_ILLUSTRATION_SVG = `
  <svg width="146" height="136" viewBox="0 0 146 136" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <circle cx="73" cy="70" r="58" fill="rgba(255,255,255,0.14)"/>
    <line x1="73" y1="14" x2="73" y2="28" stroke="#EDE9FE" stroke-width="4" stroke-linecap="round"/>
    <circle cx="73" cy="12" r="5" fill="#FDE68A"/>
    <rect x="33" y="28" width="80" height="58" rx="22" fill="#FFFFFF"/>
    <rect x="43" y="40" width="60" height="32" rx="12" fill="#2E1065"/>
    <circle cx="59" cy="55" r="5.5" fill="#A78BFA"/>
    <circle cx="87" cy="55" r="5.5" fill="#A78BFA"/>
    <circle cx="60.5" cy="53.5" r="2" fill="#FFFFFF"/>
    <circle cx="88.5" cy="53.5" r="2" fill="#FFFFFF"/>
    <path d="M65 64C68 67 78 67 81 64" stroke="#C4B5FD" stroke-width="2.5" stroke-linecap="round"/>
    <rect x="23" y="47" width="8" height="20" rx="4" fill="#EDE9FE"/>
    <rect x="115" y="47" width="8" height="20" rx="4" fill="#EDE9FE"/>
    <rect x="45" y="90" width="56" height="30" rx="14" fill="#EDE9FE"/>
    <circle cx="73" cy="105" r="7" fill="#7C3AED"/>
    <path d="M70 105L72.5 107.5L76.5 103" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
  </svg>
`;

export async function mountQuizRunner({
  container,
  topicTag,
  level = "Beginner",
  mode = "lesson_quiz",
  planId = null,
  moduleId = null,
  challengedFriend = null,
  count = 3,
  onComplete = null,
}) {
  container.innerHTML = `<div class="card"><p class="muted">Generating ${mode === "arena" ? "Study Arena challenge" : "quiz"} for <strong>${escapeHtml(topicTag)}</strong>...</p></div>`;

  let quiz;
  try {
    quiz = await api.generateQuiz({ topic_tag: topicTag, level, count, mode });
  } catch (err) {
    container.innerHTML = `<div class="card"><p class="muted">Failed to generate quiz: ${escapeHtml(err.message)}</p></div>`;
    return;
  }

  const answers = new Array(quiz.questions.length).fill(-1);

  const renderQuestions = () => {
    container.innerHTML = `
      <div class="card">
        <div class="card-header">
          <h3>${mode === "arena" ? "Study Arena Challenge" : "Practice Test"}: ${escapeHtml(topicTag)}</h3>
          <span class="badge badge-purple">${escapeHtml(quiz.ai_source)}</span>
        </div>
        <div class="list-stack">
          ${quiz.questions
            .map(
              (q, qIdx) => `
              <div class="list-item" style="flex-direction:column;align-items:stretch;">
                <div><strong>Q${qIdx + 1}.</strong> ${escapeHtml(q.question)}</div>
                <div>
                  ${q.options
                    .map(
                      (opt, oIdx) => `
                    <button type="button" class="quiz-option ${answers[qIdx] === oIdx ? "selected" : ""}" data-q="${qIdx}" data-o="${oIdx}">
                      <span class="option-text">${escapeHtml(opt)}</span>
                      <span class="answer-indicator" aria-hidden="true">
                      ${answers[qIdx] === oIdx ? "✓" : ""}
                      </span>
                    </button>
                  `
                    )
                    .join("")}
                </div>
              </div>
            `
            )
            .join("")}
        </div>
        <div class="form-row">
          <button id="submit-quiz-btn" class="btn btn-primary">Submit Answers</button>
        </div>
      </div>
    `;

    container.querySelectorAll(".quiz-option").forEach((btn) => {
      btn.addEventListener("click", () => {
        const q = Number(btn.dataset.q);
        const o = Number(btn.dataset.o);
        answers[q] = o;
        renderQuestions();
      });
    });

    const submitBtn = container.querySelector("#submit-quiz-btn");
    submitBtn.addEventListener("click", async () => {
      if (answers.some((a) => a === -1)) {
        showToast("Please answer all questions before submitting.");
        return;
      }
      if (submitBtn.disabled) return;
      submitBtn.disabled = true;
      submitBtn.textContent = "Submitting...";

      let res;
      try {
        res = await api.submitQuiz({
          plan_id: planId,
          module_id: moduleId,
          topic_tag: topicTag,
          mode,
          challenged_friend_id: challengedFriend?.id ?? null,
          questions: quiz.questions,
          answers,
        });
      } catch (err) {
        submitBtn.disabled = false;
        submitBtn.textContent = "Submit Answers";
        showToast(err.message || "Failed to submit quiz.");
        return;
      }

      const challengeBanner = res.challenged_friend
        ? `
          <div class="arena-vs-banner">
            <div>
              <strong>Study Arena Match vs. ${escapeHtml(res.challenged_friend.display_name)} (@${escapeHtml(res.challenged_friend.username)})</strong>
              <div class="muted">You scored ${res.score}/${res.total} (${res.accuracy}%) and earned +${res.xp_earned} XP toward your Friends Leaderboard!</div>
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
              <div class="muted">You scored ${res.accuracy}% on ${escapeHtml(topicTag)}. Your Study Planner task is now marked complete${res.planner_xp_earned ? ` (+${res.planner_xp_earned} Planner XP)` : ""}.</div>
            </div>
            <span class="badge badge-success">${res.planner_xp_earned ? `+${res.planner_xp_earned} XP` : "Completed"}</span>
          </div>
        `
        : "";

      container.innerHTML = `
        <div class="card">
          ${challengeBanner}
          ${plannerBanner}
          <h3>Results: ${res.score} / ${res.total} (${res.accuracy}%)</h3>
          <p class="muted">Earned <strong>+${res.points_earned} points</strong> and <strong>+${res.xp_earned} XP</strong>!</p>
          <div class="list-stack" style="margin-top:12px;">
            ${res.results
              .map(
                (item, idx) => `
              <div class="list-item" style="flex-direction:column;align-items:flex-start;">
                <div>
                  <span class="badge ${item.is_correct ? "badge-success" : "badge-danger"}">
                    ${item.is_correct ? "Correct" : "Needs Review"}
                  </span>
                  <strong> Q${idx + 1}:</strong> ${escapeHtml(item.question)}
                </div>
                <div class="muted">${escapeHtml(item.explanation)}</div>
              </div>
            `
              )
              .join("")}
          </div>
        </div>
      `;

      const totalXpToast = res.xp_earned + (res.planner_xp_earned || 0);
      if (res.practice_task_completed) {
        showToast(`Practice task completed! +${totalXpToast} total XP earned.`);
      } else {
        showToast(`Saved! +${res.xp_earned} XP earned.`);
      }
      if (onComplete) await onComplete(res);
    });
  };

  renderQuestions();
}
