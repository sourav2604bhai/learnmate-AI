import { api } from "./api.js";
import { escapeHtml, renderEmptyState, renderErrorBox, renderStatCard, showToast } from "./components.js";

const EVENT_LABELS = {
  no_face: "No Face Detected",
  multiple_faces: "Multiple Faces",
  looking_away: "Looking Away",
  phone_detected: "Phone Detected",
  suspicious_movement: "Suspicious Movement",
  camera_interrupted: "Camera Interrupted",
  tab_switch: "Tab Switch",
  window_blur: "Window Focus Lost",
  fullscreen_exit: "Fullscreen Exited",
  quiz_locked: "Examination Locked",
  quiz_unlocked: "Examination Unlocked",
  quiz_terminated: "Auto-Terminated (3 Locks)",
  admin_terminated: "Terminated by Admin",
  admin_unlocked: "Unlocked by Admin",
  admin_locked: "Locked by Admin",
};

export async function renderAdminProctorView(container, { state }) {
  const flaggedOnly = Boolean(state.adminProctorFlaggedOnly);
  const res = await api.adminListProctorAttempts(flaggedOnly);
  const attempts = res.attempts || [];
  const selectedId = state.adminSelectedProctorId || attempts[0]?.session_id || null;

  const flaggedCount = attempts.filter((a) => a.flagged).length;
  const completedCount = attempts.filter((a) => a.status === "completed").length;
  const avgViolation = attempts.length
    ? Math.round((attempts.reduce((acc, a) => acc + Number(a.violation_score || 0), 0) / attempts.length) * 10) / 10
    : 0;

  let detail = null;
  if (selectedId) {
    try {
      const dRes = await api.adminGetProctorAttempt(selectedId);
      detail = dRes.attempt;
    } catch {
      detail = null;
    }
  }

  container.innerHTML = `
    <div class="stat-grid" style="margin-bottom:18px;">
      ${renderStatCard("Proctored Attempts", String(attempts.length), `${completedCount} completed`)}
      ${renderStatCard("Flagged for Review", String(flaggedCount), "Assistive review queue")}
      ${renderStatCard("Avg Violation Score", String(avgViolation), "0–100 scale")}
      ${renderStatCard("Active Filter", flaggedOnly ? "Flagged Only" : "All Attempts", "Click row to inspect")}
    </div>

    <div class="card" style="margin-bottom:18px;">
      <div class="card-header">
        <div>
          <h2>Admin Proctoring Dashboard</h2>
          <p class="muted">Inspect student quiz attempts, suspicious activity timelines, and final proctoring scores. Automated flags assist human review and never auto-penalize students.</p>
        </div>
        <div class="pill-group">
          <button type="button" class="pill-btn ${!flaggedOnly ? "active" : ""}" data-proctor-filter="all">All Attempts</button>
          <button type="button" class="pill-btn ${flaggedOnly ? "active" : ""}" data-proctor-filter="flagged">Flagged Only</button>
        </div>
      </div>

      ${
        attempts.length
          ? `<div class="table-wrap" style="margin-top:12px;">
              <table>
                <thead>
                  <tr>
                    <th>Student</th>
                    <th>Quiz Topic</th>
                    <th>Status</th>
                    <th>Quiz Score</th>
                    <th>Warnings</th>
                    <th>Violation Score</th>
                    <th>Review</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  ${attempts
                    .map(
                      (a) => `
                    <tr class="${detail?.session_id === a.session_id ? "proctor-row-selected" : ""}">
                      <td><strong>${escapeHtml(a.display_name)}</strong><div class="muted">@${escapeHtml(a.username)}</div></td>
                      <td>${escapeHtml(a.topic_tag)}<div class="muted">${escapeHtml(a.difficulty)}</div></td>
                      <td>
                        <span class="badge ${a.is_terminated ? "badge-danger" : a.is_locked ? "badge-warning" : a.status === "completed" ? "badge-success" : "badge-purple"}">
                          ${a.is_terminated ? "terminated" : a.is_locked ? `locked (${a.lock_count}/3)` : escapeHtml(a.status)}
                        </span>
                      </td>
                      <td>${a.total ? `${a.score}/${a.total} (${a.accuracy}%)` : "In progress"}</td>
                      <td>${a.warning_count} (${a.suspicious_count} events)</td>
                      <td>
                        <span class="proctor-level-pill level-${escapeHtml(a.warning_level)}">${a.violation_score} · ${escapeHtml(a.warning_level.toUpperCase())}</span>
                      </td>
                      <td>
                        <span class="badge ${
                          a.review_status === "cleared"
                            ? "badge-success"
                            : a.review_status === "flagged_confirmed"
                            ? "badge-danger"
                            : a.flagged
                            ? "badge-warning"
                            : "badge-purple"
                        }">${escapeHtml(a.review_status.replace("_", " "))}</span>
                      </td>
                      <td>
                        <button type="button" class="btn btn-secondary btn-sm admin-inspect-attempt" data-id="${a.session_id}">Inspect</button>
                      </td>
                    </tr>`
                    )
                    .join("")}
                </tbody>
              </table>
            </div>`
          : renderEmptyState({
              icon: "🎥",
              title: "No proctored quiz attempts yet",
              subtitle: "Attempts taken with AI Live Proctored Mode will appear here with full timelines.",
            })
      }
    </div>

    ${
      detail
        ? `
      <div class="card">
        <div class="card-header">
          <div>
            <h3>Attempt #${detail.session_id} — ${escapeHtml(detail.display_name)} (@${escapeHtml(detail.username)})</h3>
            <div class="muted">
              Topic: ${escapeHtml(detail.topic_tag)} · Started: ${escapeHtml(detail.started_at)}
              ${detail.ended_at ? ` · Ended: ${escapeHtml(detail.ended_at)}` : ""}
            </div>
          </div>
          <span class="proctor-level-pill level-${escapeHtml(detail.warning_level)}">
            Proctoring Score: ${detail.violation_score} / 100
          </span>
        </div>

        <div class="stat-grid" style="margin:12px 0;">
          ${renderStatCard("Total Warnings", String(detail.warning_count), `${detail.suspicious_count} logged events`)}
          ${renderStatCard("Locks / Termination", `${detail.lock_count || 0} / 3`, detail.is_terminated ? `Terminated (${detail.termination_type || "manual"})` : detail.is_locked ? "Currently Locked" : "Active / Normal")}
          ${renderStatCard("Quiz Result", detail.total ? `${detail.score}/${detail.total}` : "Not submitted", detail.accuracy !== null ? `${detail.accuracy}% accuracy` : detail.status)}
          ${renderStatCard("Review Status", detail.review_status.replace("_", " "), detail.flagged ? "Flagged for review" : "Normal")}
        </div>

        ${
          detail.is_terminated
            ? `<div class="proctor-warning-banner level-red" style="margin-bottom:12px;">
                <strong>Examination Terminated:</strong> ${escapeHtml(detail.termination_reason || "Terminated due to AI proctoring.")}
              </div>`
            : `<div class="form-row" style="margin-bottom:14px;align-items:center;">
                <input id="admin-action-reason" type="text" placeholder="Reason for lock / unlock / termination (optional)..." style="flex:2;min-width:220px;" />
                ${
                  detail.is_locked
                    ? `<button type="button" id="admin-unlock-attempt-btn" class="btn btn-secondary btn-sm">Unlock Student</button>`
                    : `<button type="button" id="admin-lock-attempt-btn" class="btn btn-secondary btn-sm">Lock Student</button>`
                }
                <button type="button" id="admin-terminate-attempt-btn" class="btn btn-danger btn-sm">Terminate Examination</button>
              </div>`
        }

        <h4 style="margin:16px 0 8px;">Suspicious Activity Timeline (${detail.events.length})</h4>
        ${
          detail.events.length
            ? `<div class="list-stack" style="margin-bottom:16px;">
                ${detail.events
                  .map(
                    (ev) => `
                  <div class="list-item" style="align-items:center;gap:12px;">
                    <div style="flex:1;">
                      <strong>${escapeHtml(EVENT_LABELS[ev.event_type] || ev.event_type)}</strong>
                      <div class="muted">${escapeHtml(ev.details || "Detected during active exam")} · Duration: ${ev.duration_seconds}s</div>
                    </div>
                    ${
                      ev.evidence_url
                        ? `<a href="${escapeHtml(ev.evidence_url)}" target="_blank" rel="noopener noreferrer" title="View captured evidence">
                            <img src="${escapeHtml(ev.evidence_url)}" alt="Proctor evidence" style="width:72px;height:54px;object-fit:cover;border-radius:6px;border:1px solid var(--border);" />
                          </a>`
                        : ""
                    }
                    <div style="text-align:right;">
                      <span class="badge ${ev.severity === "high" ? "badge-danger" : ev.severity === "medium" ? "badge-warning" : "badge-purple"}">${escapeHtml(ev.severity)} (+${ev.score_delta})</span>
                      <div class="muted" style="font-size:11px;margin-top:4px;">${escapeHtml(ev.created_at)}</div>
                    </div>
                  </div>`
                  )
                  .join("")}
              </div>`
            : `<p class="muted" style="margin-bottom:16px;">No suspicious events recorded during this quiz attempt.</p>`
        }

        <form id="admin-proctor-review-form" class="form-row" style="align-items:flex-end;">
          <div style="min-width:200px;">
            <label class="muted" style="display:block;font-size:12px;margin-bottom:4px;">Reviewer Decision</label>
            <select id="admin-review-status">
              <option value="pending" ${detail.review_status === "pending" ? "selected" : ""}>Pending Review</option>
              <option value="cleared" ${detail.review_status === "cleared" ? "selected" : ""}>Cleared (No Cheating)</option>
              <option value="flagged_confirmed" ${detail.review_status === "flagged_confirmed" ? "selected" : ""}>Confirmed Violation</option>
            </select>
          </div>
          <div style="flex:2;min-width:240px;">
            <label class="muted" style="display:block;font-size:12px;margin-bottom:4px;">Reviewer Notes</label>
            <input id="admin-review-notes" type="text" value="${escapeHtml(detail.review_notes || "")}" placeholder="Optional review notes..." />
          </div>
          <button type="submit" class="btn btn-primary">Save Review</button>
        </form>
      </div>
    `
        : ""
    }
  `;

  container.querySelectorAll("[data-proctor-filter]").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.adminProctorFlaggedOnly = btn.dataset.proctorFilter === "flagged";
      state.adminSelectedProctorId = null;
      renderAdminProctorView(container, { state });
    })
  );

  container.querySelectorAll(".admin-inspect-attempt").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.adminSelectedProctorId = Number(btn.dataset.id);
      renderAdminProctorView(container, { state });
    })
  );

  container.querySelector("#admin-terminate-attempt-btn")?.addEventListener("click", async () => {
    if (!detail) return;
    const reason = container.querySelector("#admin-action-reason")?.value.trim() || "Terminated by administrator based on AI proctoring.";
    try {
      await api.adminTerminateProctorAttempt(detail.session_id, reason);
      showToast("Student examination terminated.");
      renderAdminProctorView(container, { state });
    } catch (err) {
      container.insertAdjacentHTML("afterbegin", renderErrorBox(err));
    }
  });

  container.querySelector("#admin-unlock-attempt-btn")?.addEventListener("click", async () => {
    if (!detail) return;
    const reason = container.querySelector("#admin-action-reason")?.value.trim() || "Unlocked by administrator.";
    try {
      await api.adminUnlockProctorAttempt(detail.session_id, reason);
      showToast("Student examination unlocked.");
      renderAdminProctorView(container, { state });
    } catch (err) {
      container.insertAdjacentHTML("afterbegin", renderErrorBox(err));
    }
  });

  container.querySelector("#admin-lock-attempt-btn")?.addEventListener("click", async () => {
    if (!detail) return;
    const reason = container.querySelector("#admin-action-reason")?.value.trim() || "Locked by administrator.";
    try {
      await api.adminLockProctorAttempt(detail.session_id, reason);
      showToast("Student examination locked.");
      renderAdminProctorView(container, { state });
    } catch (err) {
      container.insertAdjacentHTML("afterbegin", renderErrorBox(err));
    }
  });

  container.querySelector("#admin-proctor-review-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!detail) return;
    try {
      await api.adminReviewProctorAttempt(detail.session_id, {
        review_status: container.querySelector("#admin-review-status").value,
        review_notes: container.querySelector("#admin-review-notes").value.trim(),
      });
      showToast("Proctoring review saved.");
      renderAdminProctorView(container, { state });
    } catch (err) {
      container.insertAdjacentHTML("afterbegin", renderErrorBox(err));
    }
  });
}
