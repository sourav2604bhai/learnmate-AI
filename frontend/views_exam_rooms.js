import { api, getAuthToken } from "./api.js";
import { escapeHtml, renderEmptyState, renderErrorBox, renderStatCard, showToast } from "./components.js";
import { LiveProctorEngine, describeCameraError, getWarningMessage } from "./proctoring.js";

let examWs = null;
let examPollTimer = null;
let examEngine = null;
let examTimerInterval = null;
let examAutosaveTimer = null;

export function cleanupExamRoomResources() {
  if (examWs) {
    try {
      examWs.close();
    } catch {}
    examWs = null;
  }
  if (examPollTimer) {
    clearInterval(examPollTimer);
    examPollTimer = null;
  }
  if (examTimerInterval) {
    clearInterval(examTimerInterval);
    examTimerInterval = null;
  }
  if (examAutosaveTimer) {
    clearInterval(examAutosaveTimer);
    examAutosaveTimer = null;
  }
  if (examEngine) {
    try {
      examEngine.stop();
    } catch {}
    examEngine = null;
  }
}

function connectExamWebSocket(roomCode, onEvent) {
  if (examWs) {
    try {
      examWs.close();
    } catch {}
    examWs = null;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const token = getAuthToken();
  const qs = token ? `?token=${encodeURIComponent(token)}` : "";
  const url = `${proto}//${window.location.host}/ws/exam-rooms/${encodeURIComponent(roomCode)}${qs}`;
  try {
    examWs = new WebSocket(url);
    examWs.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data);
        onEvent(msg);
      } catch {}
    };
  } catch {}
}

export async function renderExamRoomsView(container, { state }) {
  cleanupExamRoomResources();
  const isAdmin = Boolean(state.student?.is_admin);
  const activeCode = state.examRoomCode || null;

  if (activeCode) {
    if (isAdmin && state.examAdminMonitorMode) {
      await renderAdminExamMonitor(container, { state, roomCode: activeCode });
      return;
    }
    await renderStudentExamRoom(container, { state, roomCode: activeCode });
    return;
  }

  let rooms = [];
  let sourceQuizzes = { generated_quizzes: [], arena_rooms: [] };
  try {
    const [roomsRes, srcRes] = await Promise.all([
      api.listExamRooms(),
      isAdmin ? api.listExamSourceQuizzes().catch(() => ({ generated_quizzes: [], arena_rooms: [] })) : Promise.resolve(null),
    ]);
    rooms = roomsRes.rooms || [];
    if (srcRes) sourceQuizzes = srcRes;
  } catch (err) {
    container.innerHTML = renderErrorBox(err);
    return;
  }

  const createMode = state.examCreateMode || "independent";
  const draftQuestions = state.examDraftQuestions || [
    {
      question_type: "mcq",
      question: "",
      options: ["", "", "", ""],
      correct_index: 0,
      explanation: "",
    },
  ];
  state.examDraftQuestions = draftQuestions;

  container.innerHTML = `
    <div class="grid-2" style="margin-bottom:18px;">
      <div class="card">
        <h2>Join Examination Room</h2>
        <p class="muted">Enter the unique examination room code provided by your administrator to enter the lobby.</p>
        <form id="exam-join-form" class="form-row">
          <input id="exam-join-code" type="text" maxlength="12" placeholder="Enter room code (e.g. EX4K9P)" required style="flex:1;text-transform:uppercase;" />
          <button type="submit" class="btn btn-primary">Join Exam Room</button>
        </form>
        <div id="exam-join-error" style="margin-top:8px;"></div>
      </div>

      <div class="card">
        <h2>Examination Rules &amp; AI Proctoring</h2>
        <ul class="muted" style="margin:8px 0 0 18px;line-height:1.6;">
          <li>Wait in the lobby until the administrator starts the examination.</li>
          <li>Webcam AI proctoring monitors face presence, multiple faces, looking away, and mobile phones.</li>
          <li><strong>15 suspicious activities</strong> automatically lock your examination.</li>
          <li><strong>3 examination locks</strong> automatically terminate your examination.</li>
          <li>Administrators may also terminate an examination based on AI proctoring alerts.</li>
        </ul>
      </div>
    </div>

    ${
      isAdmin
        ? `
      <div class="card" style="margin-bottom:18px;">
        <div class="card-header">
          <div>
            <h2>Create Admin Examination Room</h2>
            <p class="muted">Create an independent examination or convert an existing Multiple Arena quiz into a proctored examination room.</p>
          </div>
          <div class="pill-group">
            <button type="button" class="pill-btn ${createMode === "independent" ? "active" : ""}" data-exam-create-mode="independent">Independent Exam</button>
            <button type="button" class="pill-btn ${createMode === "existing_quiz" ? "active" : ""}" data-exam-create-mode="existing_quiz">From Existing Quiz</button>
          </div>
        </div>

        <form id="exam-create-form" style="margin-top:12px;">
          <div class="form-row" style="margin-bottom:10px;">
            <input id="exam-title" type="text" placeholder="Examination Title (e.g. Midterm CS101)" required style="flex:2;min-width:200px;" />
            <input id="exam-topic" type="text" placeholder="Topic (e.g. Data Structures)" value="General" style="flex:1;min-width:150px;" />
            <select id="exam-difficulty">
              <option value="Beginner">Beginner</option>
              <option value="Intermediate" selected>Intermediate</option>
              <option value="Advanced">Advanced</option>
            </select>
            <input id="exam-duration" type="number" min="1" max="240" value="30" title="Duration (minutes)" style="width:110px;" />
          </div>

          <div class="form-row" style="margin-bottom:10px;">
            <input id="exam-description" type="text" placeholder="Short description (optional)" style="flex:1;min-width:200px;" />
            <input id="exam-sched-start" type="datetime-local" title="Scheduled Start (optional)" />
            <input id="exam-sched-end" type="datetime-local" title="Scheduled End (optional)" />
          </div>

          <div style="margin-bottom:10px;">
            <label class="muted" style="display:block;font-size:12px;margin-bottom:4px;">Examination Instructions &amp; Rules</label>
            <textarea id="exam-instructions" rows="2" style="width:100%;">Keep your webcam enabled, remain visible in frame, and do not switch tabs or use external devices.</textarea>
          </div>

          <div class="form-row" style="margin-bottom:12px;gap:16px;align-items:center;">
            <label class="proctor-toggle-pill"><input id="exam-proctor-enabled" type="checkbox" checked /><span>Enable AI Proctoring</span></label>
            <label class="proctor-toggle-pill"><input id="exam-require-webcam" type="checkbox" checked /><span>Require Webcam Verification</span></label>
            <label class="proctor-toggle-pill"><input id="exam-allow-late" type="checkbox" checked /><span>Allow Late Join</span></label>
          </div>

          ${
            createMode === "existing_quiz"
              ? `
            <div style="margin-bottom:14px;padding:12px;border:1px solid var(--border);border-radius:10px;">
              <label class="muted" style="display:block;font-size:12px;margin-bottom:6px;">Select Existing Quiz or Arena Room</label>
              <select id="exam-source-select" style="width:100%;" required>
                <option value="">-- Choose an existing quiz or Arena room --</option>
                ${(sourceQuizzes.generated_quizzes || [])
                  .map(
                    (q) => `<option value="quiz:${q.id}">Quiz #${q.id} — ${escapeHtml(q.topic_tag)} (${escapeHtml(q.difficulty)}, ${q.question_count} Qs)</option>`
                  )
                  .join("")}
                ${(sourceQuizzes.arena_rooms || [])
                  .map(
                    (a) => `<option value="arena:${a.id}">Arena #${escapeHtml(a.room_code)} — ${escapeHtml(a.topic_tag)} (${escapeHtml(a.difficulty)}, ${a.question_count} Qs)</option>`
                  )
                  .join("")}
              </select>
            </div>
          `
              : `
            <div style="margin-bottom:14px;">
              <div class="card-header" style="margin-bottom:8px;">
                <h4 style="margin:0;">Questions (${draftQuestions.length})</h4>
                <button type="button" id="exam-add-q-btn" class="btn btn-secondary btn-sm">+ Add Question</button>
              </div>
              <div id="exam-questions-builder" class="list-stack">
                ${draftQuestions
                  .map(
                    (q, idx) => `
                  <div class="list-item" style="flex-direction:column;align-items:stretch;gap:8px;" data-q-idx="${idx}">
                    <div class="form-row" style="justify-content:space-between;">
                      <strong>Question ${idx + 1}</strong>
                      ${draftQuestions.length > 1 ? `<button type="button" class="btn btn-secondary btn-sm exam-remove-q" data-idx="${idx}">Remove</button>` : ""}
                    </div>
                    <input type="text" class="exam-q-text" data-idx="${idx}" value="${escapeHtml(q.question)}" placeholder="Enter question prompt..." required />
                    <div class="grid-2" style="gap:8px;">
                      ${[0, 1, 2, 3]
                        .map(
                          (oIdx) => `<input type="text" class="exam-q-opt" data-idx="${idx}" data-opt="${oIdx}" value="${escapeHtml(q.options?.[oIdx] || "")}" placeholder="Option ${String.fromCharCode(65 + oIdx)}" required />`
                        )
                        .join("")}
                    </div>
                    <div class="form-row">
                      <label class="muted" style="font-size:12px;">Correct Answer:</label>
                      <select class="exam-q-correct" data-idx="${idx}">
                        ${[0, 1, 2, 3]
                          .map((oIdx) => `<option value="${oIdx}" ${Number(q.correct_index) === oIdx ? "selected" : ""}>Option ${String.fromCharCode(65 + oIdx)}</option>`)
                          .join("")}
                      </select>
                    </div>
                  </div>
                `
                  )
                  .join("")}
              </div>
            </div>
          `
          }

          <button type="submit" class="btn btn-primary">Create Examination Room</button>
        </form>
        <div id="exam-create-error" style="margin-top:8px;"></div>
      </div>
    `
        : ""
    }

    <div class="card">
      <div class="card-header">
        <div>
          <h3>${isAdmin ? "Managed Examination Rooms" : "My Examination Rooms"} (${rooms.length})</h3>
          <p class="muted">${isAdmin ? "Start, end, or monitor live AI-proctored examination rooms." : "Rooms you have joined using an examination code."}</p>
        </div>
      </div>
      ${
        rooms.length
          ? `<div class="list-stack" style="margin-top:12px;">
              ${rooms
                .map(
                  (r) => `
                <div class="list-item" style="align-items:center;gap:12px;">
                  <div style="flex:1;">
                    <strong>${escapeHtml(r.title)}</strong>
                    <div class="muted">
                      Code: <strong>#${escapeHtml(r.room_code)}</strong> · ${escapeHtml(r.topic_tag)} · ${r.question_count} Qs · ${r.duration_minutes} mins
                      ${isAdmin ? ` · ${r.student_count || 0} students (${r.locked_count || 0} locked, ${r.terminated_count || 0} terminated)` : ""}
                    </div>
                  </div>
                  <span class="badge ${r.status === "active" ? "badge-success" : r.status === "lobby" ? "badge-warning" : "badge-purple"}">${escapeHtml(r.status.toUpperCase())}</span>
                  ${
                    isAdmin
                      ? `<button type="button" class="btn btn-primary btn-sm exam-open-monitor" data-code="${escapeHtml(r.room_code)}">Monitor &amp; Controls</button>`
                      : `<button type="button" class="btn btn-primary btn-sm exam-enter-room" data-code="${escapeHtml(r.room_code)}">Open Room</button>`
                  }
                </div>`
                )
                .join("")}
            </div>`
          : renderEmptyState({
              icon: "🛡️",
              title: isAdmin ? "No examination rooms created yet" : "No examination rooms joined yet",
              subtitle: isAdmin ? "Create an independent exam or convert an existing quiz above." : "Enter an examination room code above to join a lobby.",
            })
      }
    </div>
  `;

  container.querySelector("#exam-join-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const code = container.querySelector("#exam-join-code")?.value.trim().toUpperCase();
    const errEl = container.querySelector("#exam-join-error");
    if (!code) return;
    try {
      await api.joinExamRoom(code);
      state.examRoomCode = code;
      state.examAdminMonitorMode = false;
      renderExamRoomsView(container, { state });
    } catch (err) {
      if (errEl) errEl.innerHTML = renderErrorBox(err);
    }
  });

  container.querySelectorAll("[data-exam-create-mode]").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.examCreateMode = btn.dataset.examCreateMode;
      renderExamRoomsView(container, { state });
    })
  );

  const syncDraftFromDom = () => {
    container.querySelectorAll("#exam-questions-builder [data-q-idx]").forEach((card) => {
      const idx = Number(card.dataset.qIdx);
      if (!state.examDraftQuestions[idx]) return;
      state.examDraftQuestions[idx].question = card.querySelector(".exam-q-text")?.value || "";
      state.examDraftQuestions[idx].options = [0, 1, 2, 3].map(
        (o) => card.querySelector(`.exam-q-opt[data-opt="${o}"]`)?.value || ""
      );
      state.examDraftQuestions[idx].correct_index = Number(card.querySelector(".exam-q-correct")?.value || 0);
    });
  };

  container.querySelector("#exam-add-q-btn")?.addEventListener("click", () => {
    syncDraftFromDom();
    state.examDraftQuestions.push({
      question_type: "mcq",
      question: "",
      options: ["", "", "", ""],
      correct_index: 0,
      explanation: "",
    });
    renderExamRoomsView(container, { state });
  });

  container.querySelectorAll(".exam-remove-q").forEach((btn) =>
    btn.addEventListener("click", () => {
      syncDraftFromDom();
      const idx = Number(btn.dataset.idx);
      state.examDraftQuestions.splice(idx, 1);
      renderExamRoomsView(container, { state });
    })
  );

  container.querySelector("#exam-create-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = container.querySelector("#exam-create-error");
    if (createMode === "independent") syncDraftFromDom();

    const payload = {
      title: container.querySelector("#exam-title")?.value.trim(),
      topic_tag: container.querySelector("#exam-topic")?.value.trim() || "General",
      difficulty: container.querySelector("#exam-difficulty")?.value || "Intermediate",
      duration_minutes: Number(container.querySelector("#exam-duration")?.value || 30),
      description: container.querySelector("#exam-description")?.value.trim() || "",
      instructions: container.querySelector("#exam-instructions")?.value.trim() || "",
      scheduled_start_at: container.querySelector("#exam-sched-start")?.value || null,
      scheduled_end_at: container.querySelector("#exam-sched-end")?.value || null,
      proctoring_enabled: Boolean(container.querySelector("#exam-proctor-enabled")?.checked),
      require_webcam: Boolean(container.querySelector("#exam-require-webcam")?.checked),
      allow_late_join: Boolean(container.querySelector("#exam-allow-late")?.checked),
      source_type: createMode,
      questions: createMode === "independent" ? state.examDraftQuestions : [],
    };

    if (createMode === "existing_quiz") {
      const sel = container.querySelector("#exam-source-select")?.value || "";
      if (sel.startsWith("quiz:")) payload.source_quiz_id = Number(sel.split(":")[1]);
      else if (sel.startsWith("arena:")) payload.source_arena_room_id = Number(sel.split(":")[1]);
    }

    try {
      const res = await api.createExamRoom(payload);
      showToast(`Examination room #${res.room.room_code} created!`);
      state.examRoomCode = res.room.room_code;
      state.examAdminMonitorMode = true;
      renderExamRoomsView(container, { state });
    } catch (err) {
      if (errEl) errEl.innerHTML = renderErrorBox(err);
    }
  });

  container.querySelectorAll(".exam-open-monitor").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.examRoomCode = btn.dataset.code;
      state.examAdminMonitorMode = true;
      renderExamRoomsView(container, { state });
    })
  );

  container.querySelectorAll(".exam-enter-room").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.examRoomCode = btn.dataset.code;
      state.examAdminMonitorMode = false;
      renderExamRoomsView(container, { state });
    })
  );
}

async function renderAdminExamMonitor(container, { state, roomCode }) {
  let monitorData;
  try {
    monitorData = await api.monitorExamRoom(roomCode);
  } catch (err) {
    container.innerHTML = renderErrorBox(err);
    return;
  }

  const { room, students } = monitorData;
  const selectedSid = state.examMonitorSelectedStudentId || students[0]?.student_id || null;
  const selectedStudent = students.find((s) => s.student_id === selectedSid) || null;

  const lockedCount = students.filter((s) => s.is_locked && !s.is_terminated).length;
  const terminatedCount = students.filter((s) => s.is_terminated).length;
  const activeCount = students.filter((s) => s.status === "in_progress").length;

  container.innerHTML = `
    <div class="card" style="margin-bottom:18px;">
      <div class="card-header">
        <div>
          <span class="badge ${room.status === "active" ? "badge-success" : room.status === "lobby" ? "badge-warning" : "badge-purple"}">${escapeHtml(room.status.toUpperCase())}</span>
          <h2 style="margin:6px 0 2px;">${escapeHtml(room.title)} — Room #${escapeHtml(room.room_code)}</h2>
          <p class="muted">${escapeHtml(room.topic_tag)} · ${room.question_count} Questions · ${room.duration_minutes} mins · AI Proctoring: ${room.proctoring_enabled ? "ON" : "OFF"}</p>
        </div>
        <div class="form-row" style="gap:8px;">
          <button type="button" id="exam-copy-code-btn" class="btn btn-secondary btn-sm">Copy Code: ${escapeHtml(room.room_code)}</button>
          ${room.status === "lobby" ? `<button type="button" id="exam-start-room-btn" class="btn btn-primary btn-sm">Start Examination</button>` : ""}
          ${room.status !== "ended" ? `<button type="button" id="exam-end-room-btn" class="btn btn-danger btn-sm">End Examination</button>` : ""}
          <button type="button" id="exam-back-list-btn" class="btn btn-secondary btn-sm">Back to Rooms</button>
        </div>
      </div>

      <div class="stat-grid" style="margin-top:12px;">
        ${renderStatCard("Total Joined", String(students.length), `${activeCount} active now`)}
        ${renderStatCard("Locked Students", String(lockedCount), "Auto-lock at 15 events")}
        ${renderStatCard("Terminated", String(terminatedCount), "Auto at 3 locks or manual")}
        ${renderStatCard("Room Status", room.status.toUpperCase(), room.started_at ? `Started: ${room.started_at}` : "Waiting in lobby")}
      </div>
    </div>

    <div class="card" style="margin-bottom:18px;">
      <h3>Live Student Proctoring &amp; Controls</h3>
      ${
        students.length
          ? `<div class="table-wrap" style="margin-top:12px;">
              <table>
                <thead>
                  <tr>
                    <th>Student</th>
                    <th>Status</th>
                    <th>Suspicious</th>
                    <th>Locks</th>
                    <th>Violation</th>
                    <th>Score</th>
                    <th>Admin Controls</th>
                  </tr>
                </thead>
                <tbody>
                  ${students
                    .map(
                      (s) => `
                    <tr class="${selectedStudent?.student_id === s.student_id ? "proctor-row-selected" : ""}">
                      <td><strong>${escapeHtml(s.display_name)}</strong><div class="muted">@${escapeHtml(s.username)}</div></td>
                      <td>
                        <span class="badge ${
                          s.is_terminated
                            ? "badge-danger"
                            : s.is_locked
                            ? "badge-warning"
                            : s.status === "submitted"
                            ? "badge-success"
                            : "badge-purple"
                        }">${escapeHtml(s.status.replace("_", " "))}</span>
                      </td>
                      <td>${s.suspicious_count} events</td>
                      <td>${s.lock_count} / 3</td>
                      <td><span class="proctor-level-pill level-${escapeHtml(s.warning_level)}">${s.violation_score} · ${escapeHtml(s.warning_level.toUpperCase())}</span></td>
                      <td>${s.status === "submitted" ? `${s.score}/${s.total} (${s.accuracy}%)` : "--"}</td>
                      <td>
                        <div class="form-row" style="gap:6px;">
                          <button type="button" class="btn btn-secondary btn-sm exam-inspect-student" data-sid="${s.student_id}">Inspect</button>
                          ${
                            !s.is_terminated && s.status !== "submitted"
                              ? `
                                ${
                                  s.is_locked
                                    ? `<button type="button" class="btn btn-secondary btn-sm exam-unlock-student" data-sid="${s.student_id}">Unlock</button>`
                                    : `<button type="button" class="btn btn-secondary btn-sm exam-lock-student" data-sid="${s.student_id}">Lock</button>`
                                }
                                <button type="button" class="btn btn-danger btn-sm exam-terminate-student" data-sid="${s.student_id}">Terminate</button>
                              `
                              : ""
                          }
                        </div>
                      </td>
                    </tr>`
                    )
                    .join("")}
                </tbody>
              </table>
            </div>`
          : renderEmptyState({
              icon: "👥",
              title: "No students have joined yet",
              subtitle: `Share room code #${room.room_code} with students to join the lobby.`,
            })
      }
    </div>

    ${
      selectedStudent
        ? `
      <div class="card">
        <div class="card-header">
          <div>
            <h3>Proctoring Timeline — ${escapeHtml(selectedStudent.display_name)} (@${escapeHtml(selectedStudent.username)})</h3>
            <div class="muted">
              Status: ${escapeHtml(selectedStudent.status)} · Suspicious: ${selectedStudent.suspicious_count} · Locks: ${selectedStudent.lock_count}/3
              ${selectedStudent.is_terminated ? ` · Terminated: ${escapeHtml(selectedStudent.termination_reason)}` : ""}
            </div>
          </div>
        </div>
        ${
          selectedStudent.events?.length
            ? `<div class="list-stack" style="margin-top:12px;">
                ${selectedStudent.events
                  .map(
                    (ev) => `
                  <div class="list-item" style="align-items:center;gap:12px;">
                    <div style="flex:1;">
                      <strong>${escapeHtml(ev.event_type.replace(/_/g, " "))}</strong>
                      <div class="muted">${escapeHtml(ev.details || "Detected during active exam")} · Duration: ${ev.duration_seconds}s</div>
                    </div>
                    ${
                      ev.evidence_url
                        ? `<a href="${escapeHtml(ev.evidence_url)}" target="_blank" rel="noopener noreferrer" title="View screenshot evidence">
                            <img src="${escapeHtml(ev.evidence_url)}" alt="Evidence" style="width:72px;height:54px;object-fit:cover;border-radius:6px;border:1px solid var(--border);" />
                          </a>`
                        : ""
                    }
                    <div style="text-align:right;">
                      <span class="badge ${ev.severity === "high" ? "badge-danger" : ev.severity === "medium" ? "badge-warning" : "badge-purple"}">${escapeHtml(ev.severity)}</span>
                      <div class="muted" style="font-size:11px;margin-top:4px;">${escapeHtml(ev.created_at)}</div>
                    </div>
                  </div>`
                  )
                  .join("")}
              </div>`
            : `<p class="muted" style="margin-top:12px;">No suspicious events recorded for this student.</p>`
        }
      </div>
    `
        : ""
    }
  `;

  connectExamWebSocket(roomCode, (msg) => {
    if (
      msg &&
      ["student_joined", "attempt_started", "attempt_submitted", "proctor_alert", "student_locked", "student_unlocked", "student_terminated", "exam_started", "exam_ended"].includes(
        msg.type
      )
    ) {
      renderAdminExamMonitor(container, { state, roomCode });
    }
  });

  container.querySelector("#exam-copy-code-btn")?.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(room.room_code);
      showToast(`Copied room code #${room.room_code}`);
    } catch {
      showToast(`Room code: ${room.room_code}`);
    }
  });

  container.querySelector("#exam-back-list-btn")?.addEventListener("click", () => {
    state.examRoomCode = null;
    state.examAdminMonitorMode = false;
    renderExamRoomsView(container, { state });
  });

  container.querySelector("#exam-start-room-btn")?.addEventListener("click", async () => {
    try {
      await api.startExamRoom(roomCode);
      showToast("Examination started!");
      renderAdminExamMonitor(container, { state, roomCode });
    } catch (err) {
      showToast(err.message || "Failed to start exam", "error");
    }
  });

  container.querySelector("#exam-end-room-btn")?.addEventListener("click", async () => {
    try {
      await api.endExamRoom(roomCode);
      showToast("Examination ended.");
      renderAdminExamMonitor(container, { state, roomCode });
    } catch (err) {
      showToast(err.message || "Failed to end exam", "error");
    }
  });

  container.querySelectorAll(".exam-inspect-student").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.examMonitorSelectedStudentId = Number(btn.dataset.sid);
      renderAdminExamMonitor(container, { state, roomCode });
    })
  );

  container.querySelectorAll(".exam-terminate-student").forEach((btn) =>
    btn.addEventListener("click", async () => {
      const sid = Number(btn.dataset.sid);
      const reason = window.prompt(
        "Enter termination reason (recorded in audit log):",
        "Terminated by administrator based on AI proctoring."
      );
      if (reason === null) return;
      try {
        await api.adminTerminateExamStudent(roomCode, sid, reason);
        showToast("Student examination terminated.");
        renderAdminExamMonitor(container, { state, roomCode });
      } catch (err) {
        showToast(err.message || "Failed to terminate student", "error");
      }
    })
  );

  container.querySelectorAll(".exam-unlock-student").forEach((btn) =>
    btn.addEventListener("click", async () => {
      const sid = Number(btn.dataset.sid);
      try {
        await api.adminUnlockExamStudent(roomCode, sid, "Unlocked by administrator.");
        showToast("Student examination unlocked.");
        renderAdminExamMonitor(container, { state, roomCode });
      } catch (err) {
        showToast(err.message || "Failed to unlock student", "error");
      }
    })
  );

  container.querySelectorAll(".exam-lock-student").forEach((btn) =>
    btn.addEventListener("click", async () => {
      const sid = Number(btn.dataset.sid);
      try {
        await api.adminLockExamStudent(roomCode, sid, "Manually locked by administrator.");
        showToast("Student examination locked.");
        renderAdminExamMonitor(container, { state, roomCode });
      } catch (err) {
        showToast(err.message || "Failed to lock student", "error");
      }
    })
  );
}

async function renderStudentExamRoom(container, { state, roomCode }) {
  let roomData;
  try {
    roomData = await api.getExamRoom(roomCode);
  } catch (err) {
    container.innerHTML = renderErrorBox(err);
    return;
  }

  const { room, attempt, proctor_session: proctorSession } = roomData;

  if (!attempt) {
    try {
      await api.joinExamRoom(roomCode);
      return renderStudentExamRoom(container, { state, roomCode });
    } catch (err) {
      container.innerHTML = renderErrorBox(err);
      return;
    }
  }

  // Terminated state (automatic 3-lock OR admin manual)
  if (attempt.is_terminated || attempt.status === "terminated" || proctorSession?.is_terminated) {
    const reason =
      attempt.termination_reason ||
      proctorSession?.termination_reason ||
      "Your examination has been terminated.";
    container.innerHTML = `
      <div class="card">
        <div class="proctor-warning-banner level-red" style="margin-bottom:14px;">
          <strong>Examination Terminated</strong>
        </div>
        <h2>${escapeHtml(room.title)} (#${escapeHtml(room.room_code)})</h2>
        <p style="margin:10px 0;">${escapeHtml(reason)}</p>
        <p class="muted">Further examination access has been disabled and this termination has been recorded.</p>
        <button type="button" id="exam-leave-room-btn" class="btn btn-secondary" style="margin-top:12px;">Back to Exam Rooms</button>
      </div>
    `;
    container.querySelector("#exam-leave-room-btn")?.addEventListener("click", () => {
      state.examRoomCode = null;
      renderExamRoomsView(container, { state });
    });
    return;
  }

  // Submitted state
  if (attempt.status === "submitted") {
    container.innerHTML = `
      <div class="card">
        <span class="badge badge-success">SUBMITTED</span>
        <h2 style="margin-top:8px;">${escapeHtml(room.title)} — Completed</h2>
        <div class="stat-grid" style="margin:14px 0;">
          ${renderStatCard("Score", `${attempt.score} / ${attempt.total}`, `${attempt.accuracy}% accuracy`)}
          ${renderStatCard("Locks", `${attempt.lock_count} / 3`, "Proctoring record")}
        </div>
        <button type="button" id="exam-leave-room-btn" class="btn btn-primary">Back to Exam Rooms</button>
      </div>
    `;
    container.querySelector("#exam-leave-room-btn")?.addEventListener("click", () => {
      state.examRoomCode = null;
      renderExamRoomsView(container, { state });
    });
    return;
  }

  // Ended room state
  if (room.status === "ended") {
    container.innerHTML = `
      <div class="card">
        <span class="badge badge-purple">ENDED</span>
        <h2 style="margin-top:8px;">${escapeHtml(room.title)}</h2>
        <p class="muted">This examination room has been ended by the administrator.</p>
        <button type="button" id="exam-leave-room-btn" class="btn btn-secondary">Back to Exam Rooms</button>
      </div>
    `;
    container.querySelector("#exam-leave-room-btn")?.addEventListener("click", () => {
      state.examRoomCode = null;
      renderExamRoomsView(container, { state });
    });
    return;
  }

  // Lobby state (waiting for admin to start) or ready to start webcam verification
  if (room.status === "lobby" || attempt.status === "waiting") {
    const isLobby = room.status === "lobby";
    container.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <span class="badge ${isLobby ? "badge-warning" : "badge-success"}">${isLobby ? "WAITING IN LOBBY" : "EXAMINATION ACTIVE"}</span>
            <h2 style="margin:8px 0 4px;">${escapeHtml(room.title)} — #${escapeHtml(room.room_code)}</h2>
            <p class="muted">${escapeHtml(room.topic_tag)} · ${room.question_count} Questions · ${room.duration_minutes} minutes</p>
          </div>
          <button type="button" id="exam-leave-room-btn" class="btn btn-secondary btn-sm">Leave</button>
        </div>

        <div style="margin:14px 0;padding:14px;border-radius:10px;border:1px solid var(--border);background:var(--surface-2, rgba(255,255,255,0.03));">
          <h4 style="margin:0 0 6px;">Instructions &amp; Rules</h4>
          <p style="margin:0;white-space:pre-wrap;">${escapeHtml(room.instructions || "Follow all examination guidelines.")}</p>
        </div>

        ${
          isLobby
            ? `<div class="muted">Waiting for the administrator to start the examination. This page will update automatically...</div>`
            : `
              <div style="margin-top:14px;">
                ${
                  room.proctoring_enabled && room.require_webcam
                    ? `<div style="margin-bottom:12px;">
                        <video id="exam-verify-video" autoplay muted playsinline style="width:240px;height:180px;border-radius:10px;background:#000;object-fit:cover;"></video>
                        <div id="exam-verify-status" class="muted" style="margin-top:6px;">Click "Verify Webcam &amp; Start Exam" to begin AI proctoring.</div>
                      </div>`
                    : ""
                }
                <button type="button" id="exam-begin-btn" class="btn btn-primary">${
                  room.proctoring_enabled && room.require_webcam ? "Verify Webcam & Start Exam" : "Start Examination"
                }</button>
                <div id="exam-begin-error" style="margin-top:8px;"></div>
              </div>
            `
        }
      </div>
    `;

    connectExamWebSocket(roomCode, (msg) => {
      if (msg && ["exam_started", "exam_ended", "student_terminated"].includes(msg.type)) {
        renderStudentExamRoom(container, { state, roomCode });
      }
    });

    if (isLobby) {
      examPollTimer = setInterval(async () => {
        try {
          const latest = await api.getExamRoom(roomCode);
          if (latest.room?.status !== "lobby" || latest.attempt?.is_terminated) {
            renderStudentExamRoom(container, { state, roomCode });
          }
        } catch {}
      }, 4000);
    }

    container.querySelector("#exam-leave-room-btn")?.addEventListener("click", () => {
      state.examRoomCode = null;
      renderExamRoomsView(container, { state });
    });

    container.querySelector("#exam-begin-btn")?.addEventListener("click", async () => {
      const errEl = container.querySelector("#exam-begin-error");
      const statusEl = container.querySelector("#exam-verify-status");
      let cameraVerified = !(room.proctoring_enabled && room.require_webcam);
      if (room.proctoring_enabled && room.require_webcam) {
        try {
          const videoEl = container.querySelector("#exam-verify-video");
          const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user" }, audio: false });
          if (videoEl) videoEl.srcObject = stream;
          stream.getTracks().forEach((t) => t.stop());
          cameraVerified = true;
          if (statusEl) statusEl.textContent = "Webcam verified.";
        } catch (camErr) {
          if (errEl) errEl.innerHTML = renderErrorBox(new Error(describeCameraError(camErr)));
          return;
        }
      }
      try {
        await api.startExamAttempt(roomCode, cameraVerified);
        renderStudentExamRoom(container, { state, roomCode });
      } catch (err) {
        if (errEl) errEl.innerHTML = renderErrorBox(err);
      }
    });
    return;
  }

  // Active Exam Runner (in_progress or locked)
  const questions = room.questions || [];
  const draftMap = new Map();
  (proctorSession?.answers_draft || []).forEach((a) => draftMap.set(a.question_index, a));

  let remainingSeconds =
    proctorSession?.remaining_seconds > 0
      ? proctorSession.remaining_seconds
      : Number(room.duration_minutes || 30) * 60;
  let isLocked = Boolean(attempt.is_locked || proctorSession?.is_locked);
  let lockReason = attempt.lock_reason || proctorSession?.lock_reason || "Suspicious activity threshold reached.";
  let lockCount = Number(attempt.lock_count ?? proctorSession?.lock_count ?? 0);
  let suspiciousCount = Number(proctorSession?.suspicious_count ?? 0);

  const renderLockBanner = () => {
    const overlay = container.querySelector("#exam-lock-overlay");
    const submitBtn = container.querySelector("#exam-submit-btn");
    if (overlay) {
      overlay.classList.toggle("hidden", !isLocked);
      const reasonEl = overlay.querySelector("#exam-lock-reason-text");
      if (reasonEl) reasonEl.textContent = `${lockReason} (Lock ${lockCount} of 3)`;
    }
    if (submitBtn) submitBtn.disabled = isLocked;
  };

  container.innerHTML = `
    <div class="card" style="margin-bottom:14px;">
      <div class="card-header">
        <div>
          <h2 style="margin:0;">${escapeHtml(room.title)} — #${escapeHtml(room.room_code)}</h2>
          <div class="muted">${questions.length} Questions · AI Proctoring: ${room.proctoring_enabled ? "Active" : "Off"}</div>
        </div>
        <div class="form-row" style="gap:10px;align-items:center;">
          <span class="badge badge-purple" id="exam-proctor-badge">Suspicious: ${suspiciousCount} · Locks: ${lockCount}/3</span>
          <span class="badge badge-warning" id="exam-timer-badge">Time: ${Math.floor(remainingSeconds / 60)}:${String(remainingSeconds % 60).padStart(2, "0")}</span>
        </div>
      </div>
      ${
        room.proctoring_enabled
          ? `<div class="form-row" style="margin-top:10px;align-items:center;gap:12px;">
              <video id="exam-live-video" autoplay muted playsinline style="width:140px;height:105px;border-radius:8px;background:#000;object-fit:cover;"></video>
              <div id="exam-live-proctor-msg" class="muted">AI Proctoring monitoring active...</div>
            </div>`
          : ""
      }
    </div>

    <div id="exam-lock-overlay" class="card proctor-warning-banner level-red ${isLocked ? "" : "hidden"}" style="margin-bottom:14px;">
      <strong>Examination Locked</strong>
      <p id="exam-lock-reason-text" style="margin:6px 0 0;">${escapeHtml(lockReason)} (Lock ${lockCount} of 3)</p>
      <p class="muted" style="margin:4px 0 0;">Further interaction is blocked until unlocked. Reaching 3 locks automatically terminates your examination.</p>
    </div>

    <form id="exam-questions-form" class="list-stack">
      ${questions
        .map((q, idx) => {
          const saved = draftMap.get(idx) || {};
          return `
            <div class="card" data-q-index="${idx}">
              <h4 style="margin:0 0 10px;">Q${idx + 1}. ${escapeHtml(q.question)}</h4>
              ${
                q.question_type === "mcq"
                  ? `<div class="list-stack" style="gap:8px;">
                      ${(q.options || [])
                        .map(
                          (opt, oIdx) => `
                        <label class="proctor-toggle-pill" style="justify-content:flex-start;">
                          <input type="radio" name="exam-q-${idx}" value="${oIdx}" ${Number(saved.selected_index) === oIdx ? "checked" : ""} />
                          <span>${escapeHtml(opt)}</span>
                        </label>`
                        )
                        .join("")}
                    </div>`
                  : `<textarea class="exam-text-answer" data-q-index="${idx}" rows="3" style="width:100%;" placeholder="Write your answer...">${escapeHtml(saved.text_answer || "")}</textarea>`
              }
            </div>
          `;
        })
        .join("")}
      <div class="card">
        <button type="submit" id="exam-submit-btn" class="btn btn-primary" ${isLocked ? "disabled" : ""}>Submit Examination</button>
        <div id="exam-submit-error" style="margin-top:8px;"></div>
      </div>
    </form>
  `;

  const collectAnswers = () =>
    questions.map((q, idx) => {
      if (q.question_type === "mcq") {
        const checked = container.querySelector(`input[name="exam-q-${idx}"]:checked`);
        return {
          question_index: idx,
          selected_index: checked ? Number(checked.value) : null,
          text_answer: "",
        };
      }
      const ta = container.querySelector(`.exam-text-answer[data-q-index="${idx}"]`);
      return {
        question_index: idx,
        selected_index: null,
        text_answer: ta ? ta.value : "",
      };
    });

  connectExamWebSocket(roomCode, (msg) => {
    if (!msg) return;
    if (msg.type === "student_terminated" || msg.type === "exam_ended") {
      cleanupExamRoomResources();
      renderStudentExamRoom(container, { state, roomCode });
      return;
    }
    if (msg.type === "student_locked") {
      isLocked = true;
      lockReason = msg.reason || msg.session?.lock_reason || "Examination locked.";
      lockCount = Number(msg.session?.lock_count ?? msg.attempt?.lock_count ?? lockCount + 1);
      renderLockBanner();
      showToast("Your examination has been locked.", "error");
    }
    if (msg.type === "student_unlocked") {
      isLocked = false;
      renderLockBanner();
      showToast("Your examination has been unlocked.");
    }
  });

  examTimerInterval = setInterval(() => {
    if (isLocked) return;
    if (remainingSeconds > 0) remainingSeconds -= 1;
    const badge = container.querySelector("#exam-timer-badge");
    if (badge) {
      badge.textContent = `Time: ${Math.floor(remainingSeconds / 60)}:${String(remainingSeconds % 60).padStart(2, "0")}`;
    }
  }, 1000);

  if (proctorSession?.id) {
    examAutosaveTimer = setInterval(() => {
      if (isLocked) return;
      api
        .autosaveProctorProgress(proctorSession.id, {
          answers: collectAnswers(),
          elapsed_seconds: Math.max(0, Number(room.duration_minutes || 30) * 60 - remainingSeconds),
          remaining_seconds: remainingSeconds,
        })
        .catch(() => {});
    }, 8000);
  }

  if (room.proctoring_enabled && proctorSession?.id) {
    const videoEl = container.querySelector("#exam-live-video");
    const msgEl = container.querySelector("#exam-live-proctor-msg");
    examEngine = new LiveProctorEngine({
      videoEl,
      onStateChange: (st) => {
        if (msgEl) {
          msgEl.textContent = st.cameraConnected
            ? `Face status: ${st.faceStatus} · Phones: ${st.phoneVisible ? "Detected" : "None"}`
            : "Camera interrupted — restore webcam";
        }
      },
      onViolation: async (ev) => {
        const screenshot = examEngine?.captureEvidenceDataUrl() || null;
        try {
          const res = await api.logProctorEvent(proctorSession.id, {
            event_type: ev.eventType,
            duration_seconds: ev.durationSeconds || 0,
            details: ev.details || getWarningMessage(ev.eventType),
            screenshot_base64: screenshot,
          });
          const sess = res.session;
          suspiciousCount = sess.suspicious_count;
          lockCount = sess.lock_count;
          const badge = container.querySelector("#exam-proctor-badge");
          if (badge) badge.textContent = `Suspicious: ${suspiciousCount} · Locks: ${lockCount}/3`;
          if (sess.is_terminated) {
            cleanupExamRoomResources();
            renderStudentExamRoom(container, { state, roomCode });
            return;
          }
          if (sess.is_locked && !isLocked) {
            isLocked = true;
            lockReason = sess.lock_reason || getWarningMessage(ev.eventType);
            renderLockBanner();
          }
        } catch (err) {
          if (err?.status === 403) {
            cleanupExamRoomResources();
            renderStudentExamRoom(container, { state, roomCode });
          }
        }
      },
    });
    examEngine.start().catch(() => {});
  }

  container.querySelector("#exam-questions-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = container.querySelector("#exam-submit-error");
    try {
      await api.submitExamAttempt(roomCode, {
        answers: collectAnswers(),
        duration_seconds: Math.max(0, Number(room.duration_minutes || 30) * 60 - remainingSeconds),
      });
      cleanupExamRoomResources();
      showToast("Examination submitted!");
      renderStudentExamRoom(container, { state, roomCode });
    } catch (err) {
      if (errEl) errEl.innerHTML = renderErrorBox(err);
    }
  });
}
