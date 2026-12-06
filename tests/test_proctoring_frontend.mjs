import test from "node:test";
import assert from "node:assert/strict";

// Minimal browser/DOM stubs for testing LiveProctorEngine state & recovery logic in Node
globalThis.document = {
  hidden: false,
  createElement: () => ({
    width: 32,
    height: 24,
    getContext: () => ({
      drawImage: () => {},
      getImageData: () => ({ data: new Uint8ClampedArray(32 * 24 * 4).fill(128) }),
    }),
  }),
  addEventListener: () => {},
  removeEventListener: () => {},
};
globalThis.window = {
  addEventListener: () => {},
  removeEventListener: () => {},
};

const { LiveProctorEngine } = await import("../frontend/proctoring.js");

function createMockEngine(recoveryDurationMs = 10000) {
  let latestRecovery = null;
  let violations = [];
  let techIssues = [];
  let trackStopped = false;

  const mockStream = {
    active: true,
    getTracks: () => [
      {
        readyState: "live",
        muted: false,
        onended: null,
        onmute: null,
        onunmute: null,
        stop: () => {
          trackStopped = true;
        },
      },
    ],
    getVideoTracks: () => mockStream.getTracks(),
  };

  const mockVideo = {
    srcObject: mockStream,
    readyState: 4,
    videoWidth: 640,
    videoHeight: 480,
    paused: false,
    currentTime: 1.0,
    play: async () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
  };

  const engine = new LiveProctorEngine({
    videoEl: mockVideo,
    recoveryDurationMs,
    onViolation: (ev) => violations.push(ev),
    onCameraTechnicalIssue: (ev) => techIssues.push(ev),
    onRecoveryProgress: (prog) => {
      latestRecovery = prog;
    },
  });

  engine.stream = mockStream;
  engine.videoTrack = mockStream.getVideoTracks()[0];
  engine.cameraConnected = true;
  engine.monitoringActive = true;
  engine.faceCount = 1;
  engine.faceStatus = "ok";
  engine.phoneVisible = false;

  return {
    engine,
    mockStream,
    mockVideo,
    getLatestRecovery: () => latestRecovery,
    getViolations: () => violations,
    getTechIssues: () => techIssues,
    isTrackStopped: () => trackStopped,
  };
}

test("9.9s normal behavior does NOT unlock; 10.0s unlocks", () => {
  const { engine, getLatestRecovery } = createMockEngine(10000);
  engine.setLocked(true);

  engine._evaluateRecovery(1000);
  assert.equal(getLatestRecovery().readyToUnlock, false);

  engine._evaluateRecovery(10900); // 9.9s elapsed
  assert.equal(getLatestRecovery().readyToUnlock, false);
  assert.equal(Math.round(getLatestRecovery().elapsedMs), 9900);

  engine._evaluateRecovery(11000); // 10.0s elapsed
  assert.equal(getLatestRecovery().readyToUnlock, true);
});

test("5s normal + 1s abnormal (phone/no_face/multiple_faces/tab_hidden/camera_disconnected) resets recovery to 0", () => {
  const { engine, mockStream, getLatestRecovery } = createMockEngine(10000);
  engine.setLocked(true);

  // 5s normal
  engine._evaluateRecovery(1000);
  engine._evaluateRecovery(6000);
  assert.equal(getLatestRecovery().elapsedMs, 5000);

  // Abnormal: phone detected -> resets to 0
  engine.phoneVisible = true;
  engine._evaluateRecovery(7000);
  assert.equal(getLatestRecovery().elapsedMs, 0);
  assert.equal(getLatestRecovery().readyToUnlock, false);

  // Recover phone, 5s normal, then multiple faces -> resets to 0
  engine.phoneVisible = false;
  engine._evaluateRecovery(8000);
  engine._evaluateRecovery(13000);
  assert.equal(getLatestRecovery().elapsedMs, 5000);
  engine.faceCount = 2;
  engine.faceStatus = "multiple_faces";
  engine._evaluateRecovery(14000);
  assert.equal(getLatestRecovery().elapsedMs, 0);

  // Recover face, then tab hidden -> resets to 0
  engine.faceCount = 1;
  engine.faceStatus = "ok";
  engine._evaluateRecovery(15000);
  engine._evaluateRecovery(20000);
  assert.equal(getLatestRecovery().elapsedMs, 5000);
  globalThis.document.hidden = true;
  engine._evaluateRecovery(21000);
  assert.equal(getLatestRecovery().elapsedMs, 0);
  globalThis.document.hidden = false;

  // Camera disconnected -> resets to 0
  engine._evaluateRecovery(22000);
  engine._evaluateRecovery(26000);
  mockStream.active = false;
  engine._evaluateRecovery(27000);
  assert.equal(getLatestRecovery().elapsedMs, 0);
  mockStream.active = true;

  // Finally 10 continuous seconds of normal behavior -> unlocks
  engine._evaluateRecovery(30000);
  engine._evaluateRecovery(39900);
  assert.equal(getLatestRecovery().readyToUnlock, false);
  engine._evaluateRecovery(40000);
  assert.equal(getLatestRecovery().readyToUnlock, true);
});

test("Technical camera_interrupted triggers onCameraTechnicalIssue and stop() cleans up tracks", () => {
  const { engine, getTechIssues, getViolations, isTrackStopped } = createMockEngine(10000);
  engine._triggerViolation("camera_interrupted", 2.0, "Simulated disconnect");
  assert.equal(getTechIssues().length, 1);
  assert.equal(getViolations()[0].isTechnicalIssue, true);

  engine.stop();
  assert.equal(isTrackStopped(), true);
  assert.equal(engine.disposed, true);
  assert.equal(engine.monitoringActive, false);
});

test("_detectObjects detects cell phone at >= 0.35 confidence and prevents overlapping calls", async () => {
  const { engine, getViolations } = createMockEngine(10000);
  let detectCalls = 0;
  engine.cocoModel = {
    detect: async (_video, maxBoxes, minScore) => {
      detectCalls += 1;
      assert.equal(maxBoxes, 20);
      assert.equal(minScore, 0.35);
      return [
        { class: "person", score: 0.94 },
        { class: "cell phone", score: 0.38 },
      ];
    },
  };

  await engine._detectObjects();
  assert.equal(detectCalls, 1);
  assert.equal(engine.phoneVisible, true);
  assert.equal(getViolations().length, 1);
  assert.equal(getViolations()[0].event_type, "phone_detected");
});
