function parseErrorPayload(data, status) {
  if (!data) return { message: `Request failed (${status})`, code: null };
  if (typeof data.detail === "string") {
    return { message: data.detail, code: null };
  }
  if (data.detail && typeof data.detail === "object" && !Array.isArray(data.detail)) {
    return {
      message: data.detail.detail || `Request failed (${status})`,
      code: data.detail.error_code || null,
      aiStatus: data.detail.ai_status || null,
    };
  }
  if (Array.isArray(data.detail)) {
    return {
      message: data.detail.map((d) => d.msg || String(d)).join(" "),
      code: null,
    };
  }
  return { message: `Request failed (${status})`, code: null };
}

export class ApiError extends Error {
  constructor(message, { status = 500, code = null, aiStatus = null } = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.aiStatus = aiStatus;
  }
}

async function request(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401) {
    if (!window.location.pathname.startsWith("/login") && !window.location.pathname.startsWith("/signup")) {
      window.location.href = "/login";
    }
    throw new ApiError(data.detail || "Authentication required.", { status: 401 });
  }
  if (!res.ok) {
    const parsed = parseErrorPayload(data, res.status);
    throw new ApiError(parsed.message, {
      status: res.status,
      code: parsed.code,
      aiStatus: parsed.aiStatus,
    });
  }
  return data;
}

function uploadWithProgress(url, formData, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", url, true);
    xhr.withCredentials = true;

    xhr.upload.onprogress = (evt) => {
      if (evt.lengthComputable && typeof onProgress === "function") {
        onProgress(Math.round((evt.loaded / evt.total) * 100));
      }
    };

    xhr.onload = () => {
      let data = {};
      try {
        data = JSON.parse(xhr.responseText || "{}");
      } catch {
        data = {};
      }
      if (xhr.status === 401) {
        window.location.href = "/login";
        reject(new ApiError("Authentication required.", { status: 401 }));
        return;
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(data);
      } else {
        const parsed = parseErrorPayload(data, xhr.status);
        reject(new ApiError(parsed.message, { status: xhr.status, code: parsed.code }));
      }
    };

    xhr.onerror = () => reject(new ApiError("Network error during file upload.", { status: 0 }));
    xhr.send(formData);
  });
}

export const api = {
  // Auth & Profile
  getMe: () => request("/api/auth/me"),
  logout: () => request("/api/auth/logout", { method: "POST" }),
  getProgress: () => request("/api/progress"),
  updateStudent: (payload) =>
    request("/api/student", { method: "PATCH", body: JSON.stringify(payload) }),
  updatePreferences: (payload) =>
    request("/api/student/preferences", { method: "PATCH", body: JSON.stringify(payload) }),

  // Learning Plans (v1 preserved)
  listPlans: () => request("/api/plans"),
  createPlan: (payload) =>
    request("/api/plans", { method: "POST", body: JSON.stringify(payload) }),
  getPlanDetail: (planId) => request(`/api/plans/${planId}`),
  toggleModule: (moduleId, completed) =>
    request(`/api/modules/${moduleId}`, {
      method: "PATCH",
      body: JSON.stringify({ completed }),
    }),
  sendTutorMessage: (payload) =>
    request("/api/tutor/chat", { method: "POST", body: JSON.stringify(payload) }),

  // Smart Study Vault
  uploadFile: (formData, onProgress) => uploadWithProgress("/api/files/upload", formData, onProgress),
  listFiles: (params = {}) => {
    const qs = new URLSearchParams();
    if (params.subject) qs.set("subject", params.subject);
    if (params.topic) qs.set("topic", params.topic);
    if (params.q) qs.set("q", params.q);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request(`/api/files${suffix}`);
  },
  getFile: (fileId) => request(`/api/files/${fileId}`),
  deleteFile: (fileId) => request(`/api/files/${fileId}`, { method: "DELETE" }),

  // AI Personal Tutor (v2)
  listConversations: () => request("/api/tutor/conversations"),
  getConversation: (id) => request(`/api/tutor/conversations/${id}`),
  deleteConversation: (id) => request(`/api/tutor/conversations/${id}`, { method: "DELETE" }),
  askTutor: (payload) =>
    request("/api/tutor/ask", { method: "POST", body: JSON.stringify(payload) }),

  // AI Summarizer
  listSummaries: (materialId = null) =>
    request(materialId ? `/api/summaries?material_id=${materialId}` : "/api/summaries"),
  generateSummary: (payload) =>
    request("/api/summaries/generate", { method: "POST", body: JSON.stringify(payload) }),
  getSummary: (id) => request(`/api/summaries/${id}`),
  regenerateSummary: (id) => request(`/api/summaries/${id}/regenerate`, { method: "POST" }),
  deleteSummary: (id) => request(`/api/summaries/${id}`, { method: "DELETE" }),

  // Practice Arena & Quizzes
  generateQuiz: (payload) =>
    request("/api/quizzes/generate", { method: "POST", body: JSON.stringify(payload) }),
  submitQuiz: (payload) =>
    request("/api/quizzes/submit", { method: "POST", body: JSON.stringify(payload) }),
  generatePracticeQuiz: (payload) =>
    request("/api/quizzes/practice/generate", { method: "POST", body: JSON.stringify(payload) }),
  submitPracticeQuiz: (payload) =>
    request("/api/quizzes/practice/submit", { method: "POST", body: JSON.stringify(payload) }),
  getQuizHistory: () => request("/api/quizzes/history"),
  getQuizAttempt: (id) => request(`/api/quizzes/history/${id}`),
  getWeakTopics: () => request("/api/weak-topics"),

  // Live Quiz Proctoring & Admin Review
  startProctorSession: (payload) =>
    request("/api/proctoring/sessions", { method: "POST", body: JSON.stringify(payload) }),
  getActiveProctorSession: () => request("/api/proctoring/sessions/active"),
  getProctorSession: (sessionId) => request(`/api/proctoring/sessions/${sessionId}`),
  logProctorEvent: (sessionId, payload) =>
    request(`/api/proctoring/sessions/${sessionId}/events`, { method: "POST", body: JSON.stringify(payload) }),
  autosaveProctorProgress: (sessionId, payload) =>
    request(`/api/proctoring/sessions/${sessionId}/autosave`, { method: "POST", body: JSON.stringify(payload) }),
  lockProctorSession: (sessionId, payload) =>
    request(`/api/proctoring/sessions/${sessionId}/lock`, { method: "POST", body: JSON.stringify(payload) }),
  sendProctorHeartbeat: (sessionId, payload) =>
    request(`/api/proctoring/sessions/${sessionId}/heartbeat`, { method: "POST", body: JSON.stringify(payload) }),
  unlockProctorSession: (sessionId, payload = {}) =>
    request(`/api/proctoring/sessions/${sessionId}/unlock`, { method: "POST", body: JSON.stringify(payload) }),
  completeProctorSession: (sessionId, payload) =>
    request(`/api/proctoring/sessions/${sessionId}/complete`, { method: "POST", body: JSON.stringify(payload) }),
  adminListProctorAttempts: (flaggedOnly = false) =>
    request(`/api/proctoring/admin/attempts${flaggedOnly ? "?flagged_only=true" : ""}`),
  adminGetProctorAttempt: (sessionId) => request(`/api/proctoring/admin/attempts/${sessionId}`),
  adminReviewProctorAttempt: (sessionId, payload) =>
    request(`/api/proctoring/admin/attempts/${sessionId}/review`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  adminTerminateProctorAttempt: (sessionId, reason = "") =>
    request(`/api/proctoring/admin/attempts/${sessionId}/terminate`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  adminUnlockProctorAttempt: (sessionId, reason = "") =>
    request(`/api/proctoring/admin/attempts/${sessionId}/unlock`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  adminLockProctorAttempt: (sessionId, reason = "") =>
    request(`/api/proctoring/admin/attempts/${sessionId}/lock`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),

  // Admin-Controlled Examination Rooms
  listExamSourceQuizzes: () => request("/api/exam-rooms/admin/source-quizzes"),
  createExamRoom: (payload) =>
    request("/api/exam-rooms", { method: "POST", body: JSON.stringify(payload) }),
  listExamRooms: () => request("/api/exam-rooms"),
  joinExamRoom: (roomCode) =>
    request("/api/exam-rooms/join", { method: "POST", body: JSON.stringify({ room_code: roomCode }) }),
  getExamRoom: (roomCode) => request(`/api/exam-rooms/${encodeURIComponent(roomCode)}`),
  startExamRoom: (roomCode) =>
    request(`/api/exam-rooms/${encodeURIComponent(roomCode)}/start`, { method: "POST" }),
  endExamRoom: (roomCode) =>
    request(`/api/exam-rooms/${encodeURIComponent(roomCode)}/end`, { method: "POST" }),
  startExamAttempt: (roomCode, cameraVerified = false) =>
    request(`/api/exam-rooms/${encodeURIComponent(roomCode)}/start-attempt`, {
      method: "POST",
      body: JSON.stringify({ camera_verified: cameraVerified }),
    }),
  submitExamAttempt: (roomCode, payload) =>
    request(`/api/exam-rooms/${encodeURIComponent(roomCode)}/submit`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  monitorExamRoom: (roomCode) => request(`/api/exam-rooms/${encodeURIComponent(roomCode)}/monitor`),
  adminTerminateExamStudent: (roomCode, studentId, reason = "") =>
    request(`/api/exam-rooms/${encodeURIComponent(roomCode)}/students/${studentId}/terminate`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  adminUnlockExamStudent: (roomCode, studentId, reason = "") =>
    request(`/api/exam-rooms/${encodeURIComponent(roomCode)}/students/${studentId}/unlock`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  adminLockExamStudent: (roomCode, studentId, reason = "") =>
    request(`/api/exam-rooms/${encodeURIComponent(roomCode)}/students/${studentId}/lock`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),

  // Planner & Revision Planner
  getPlannerTasks: () => request("/api/planner/tasks"),
  createPlannerTask: (payload) =>
    request("/api/planner/tasks", { method: "POST", body: JSON.stringify(payload) }),
  togglePlannerTask: (taskId, completed) =>
    request(`/api/planner/tasks/${taskId}`, {
      method: "PATCH",
      body: JSON.stringify({ completed }),
    }),
  deletePlannerTask: (taskId) =>
    request(`/api/planner/tasks/${taskId}`, { method: "DELETE" }),
  listRevisionPlans: () => request("/api/planner/revision-plans"),
  generateRevisionPlan: (payload) =>
    request("/api/planner/revision-plans/generate", { method: "POST", body: JSON.stringify(payload) }),
  updateRevisionTask: (taskId, payload) =>
    request(`/api/planner/revision-tasks/${taskId}`, { method: "PATCH", body: JSON.stringify(payload) }),
  rescheduleRevisionPlan: (planId) =>
    request(`/api/planner/revision-plans/${planId}/reschedule`, { method: "POST" }),
  deleteRevisionPlan: (planId) =>
    request(`/api/planner/revision-plans/${planId}`, { method: "DELETE" }),

  // Flashcards
  listFlashcards: ({ dueOnly = false, subject = "" } = {}) => {
    const qs = new URLSearchParams();
    if (dueOnly) qs.set("due_only", "true");
    if (subject) qs.set("subject", subject);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request(`/api/flashcards${suffix}`);
  },
  createFlashcard: (payload) =>
    request("/api/flashcards", { method: "POST", body: JSON.stringify(payload) }),
  generateFlashcards: (payload) =>
    request("/api/flashcards/generate", { method: "POST", body: JSON.stringify(payload) }),
  reviewFlashcard: (cardId, rating) =>
    request(`/api/flashcards/${cardId}/review`, {
      method: "POST",
      body: JSON.stringify({ rating }),
    }),
  deleteFlashcard: (cardId) =>
    request(`/api/flashcards/${cardId}`, { method: "DELETE" }),

  // Analytics
  getAnalyticsOverview: () => request("/api/analytics/overview"),
  getAiRecommendations: (language = "en") =>
    request(`/api/analytics/recommendations?language=${encodeURIComponent(language)}`, {
      method: "POST",
    }),

  // Leaderboard, Friends & Study Arena
  getLeaderboard: (timeframe = "all", scope = "global") =>
    request(`/api/leaderboard?timeframe=${encodeURIComponent(timeframe)}&scope=${encodeURIComponent(scope)}`),
  searchFriends: (query) =>
    request(`/api/friends/search?q=${encodeURIComponent(query)}`),
  getFriends: () => request("/api/friends"),
  getFriendRequests: () => request("/api/friends/requests"),
  sendFriendRequest: (receiverId) =>
    request("/api/friends/requests", {
      method: "POST",
      body: JSON.stringify({ receiver_id: receiverId }),
    }),
  acceptFriendRequest: (requestId) =>
    request(`/api/friends/requests/${requestId}/accept`, { method: "POST" }),
  rejectFriendRequest: (requestId) =>
    request(`/api/friends/requests/${requestId}/reject`, { method: "POST" }),
  cancelFriendRequest: (requestId) =>
    request(`/api/friends/requests/${requestId}/cancel`, { method: "POST" }),
  removeFriend: (friendId) =>
    request(`/api/friends/${friendId}`, { method: "DELETE" }),
  getFriendsLeaderboard: (timeframe = "all") =>
    request(`/api/friends/leaderboard?timeframe=${encodeURIComponent(timeframe)}`),
  createArenaRoom: (payload) =>
    request("/api/arena/rooms", { method: "POST", body: JSON.stringify(payload) }),
  listArenaRooms: () => request("/api/arena/rooms"),
  getArenaRoom: (roomCode) => request(`/api/arena/rooms/${encodeURIComponent(roomCode)}`),
  joinArenaRoom: (roomCode) =>
    request(`/api/arena/rooms/${encodeURIComponent(roomCode)}/join`, { method: "POST" }),
  inviteToArenaRoom: (roomCode, friendId) =>
    request(`/api/arena/rooms/${encodeURIComponent(roomCode)}/invite`, {
      method: "POST",
      body: JSON.stringify({ friend_id: friendId }),
    }),
  submitArenaAnswer: (roomCode, payload) =>
    request(`/api/arena/rooms/${encodeURIComponent(roomCode)}/answer`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  controlArenaRoom: (roomCode, payload) =>
    request(`/api/arena/rooms/${encodeURIComponent(roomCode)}/control`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
