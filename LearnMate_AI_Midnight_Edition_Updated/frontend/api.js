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
    throw new Error(data.detail || "Authentication required.");
  }
  if (!res.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((d) => d.msg).join(" ")
      : data.detail;
    throw new Error(detail || `Request failed (${res.status})`);
  }
  return data;
}

export const api = {
  getMe: () => request("/api/auth/me"),
  logout: () => request("/api/auth/logout", { method: "POST" }),
  getProgress: () => request("/api/progress"),
  updateStudent: (payload) =>
    request("/api/student", { method: "PATCH", body: JSON.stringify(payload) }),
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
  generateQuiz: (payload) =>
    request("/api/quizzes/generate", { method: "POST", body: JSON.stringify(payload) }),
  submitQuiz: (payload) =>
    request("/api/quizzes/submit", { method: "POST", body: JSON.stringify(payload) }),
  getWeakTopics: () => request("/api/weak-topics"),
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
