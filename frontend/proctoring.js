/**
 * LearnMate AI 2.0 — Real-Time Webcam & AI Proctoring Engine
 * Uses getUserMedia + MediaPipe FaceLandmarker + TensorFlow.js COCO-SSD.
 * Maintains one authoritative MediaStream across verification and active quiz.
 * No video or audio is recorded or stored; all analysis runs live in-memory.
 */

const MEDIAPIPE_BUNDLE_URL =
  "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.18/vision_bundle.mjs";
const MEDIAPIPE_WASM_URL =
  "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.18/wasm";
const FACE_LANDMARKER_MODEL_URL =
  "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task";
const TFJS_URL = "https://cdn.jsdelivr.net/npm/@tensorflow/tfjs@4.22.0/dist/tf.min.js";
const COCO_SSD_URL =
  "https://cdn.jsdelivr.net/npm/@tensorflow-models/coco-ssd@2.2.3/dist/coco-ssd.min.js";

const WARNING_MESSAGES = {
  no_face: "Your face is not visible.",
  multiple_faces: "Multiple faces detected.",
  looking_away: "Please look at your screen.",
  phone_detected: "Please avoid using your mobile phone.",
  suspicious_movement: "Unusual head movement detected. Please face the screen.",
  camera_interrupted: "Camera blocked or disconnected. Restore your webcam.",
  tab_switch: "Tab switch detected. Stay on the quiz window.",
  window_blur: "Window focus lost. Return to the quiz immediately.",
  fullscreen_exit: "Fullscreen exited. Re-enter fullscreen to continue.",
};

let sharedFaceLandmarkerPromise = null;
let sharedCocoModelPromise = null;

function loadScriptOnce(src) {
  return new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[data-proctor-src="${src}"]`);
    if (existing) {
      if (existing.dataset.loaded === "1") return resolve();
      existing.addEventListener("load", () => resolve(), { once: true });
      existing.addEventListener("error", () => reject(new Error(`Failed to load ${src}`)), { once: true });
      return;
    }
    const script = document.createElement("script");
    script.src = src;
    script.async = true;
    script.dataset.proctorSrc = src;
    script.onload = () => {
      script.dataset.loaded = "1";
      resolve();
    };
    script.onerror = () => reject(new Error(`Failed to load ${src}`));
    document.head.appendChild(script);
  });
}

async function getFaceLandmarker() {
  if (!sharedFaceLandmarkerPromise) {
    sharedFaceLandmarkerPromise = (async () => {
      const vision = await import(MEDIAPIPE_BUNDLE_URL);
      const fileset = await vision.FilesetResolver.forVisionTasks(MEDIAPIPE_WASM_URL);
      try {
        return await vision.FaceLandmarker.createFromOptions(fileset, {
          baseOptions: { modelAssetPath: FACE_LANDMARKER_MODEL_URL, delegate: "GPU" },
          runningMode: "VIDEO",
          numFaces: 3,
          minFaceDetectionConfidence: 0.5,
          minFacePresenceConfidence: 0.5,
          minTrackingConfidence: 0.5,
        });
      } catch {
        return await vision.FaceLandmarker.createFromOptions(fileset, {
          baseOptions: { modelAssetPath: FACE_LANDMARKER_MODEL_URL, delegate: "CPU" },
          runningMode: "VIDEO",
          numFaces: 3,
          minFaceDetectionConfidence: 0.5,
          minFacePresenceConfidence: 0.5,
          minTrackingConfidence: 0.5,
        });
      }
    })();
  }
  return sharedFaceLandmarkerPromise;
}

async function getCocoSsdModel() {
  if (!sharedCocoModelPromise) {
    sharedCocoModelPromise = (async () => {
      try {
        if (!window.tf) {
          await loadScriptOnce(TFJS_URL);
        }
        if (window.tf?.ready) {
          await window.tf.ready();
        }
        if (!window.cocoSsd) {
          await loadScriptOnce(COCO_SSD_URL);
        }
        try {
          return await window.cocoSsd.load({ base: "mobilenet_v2" });
        } catch (err) {
          console.warn("[LearnMate Proctor] mobilenet_v2 failed, falling back to lite_mobilenet_v2:", err);
          return await window.cocoSsd.load({ base: "lite_mobilenet_v2" });
        }
      } catch (err) {
        sharedCocoModelPromise = null;
        throw err;
      }
    })();
  }
  return sharedCocoModelPromise;
}

export function describeCameraError(err) {
  if (!err) return "Unable to access webcam.";
  const name = err.name || "";
  if (name === "NotAllowedError" || name === "PermissionDeniedError") {
    return "Webcam permission was denied. Allow camera access in your browser site settings to take a proctored quiz.";
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return "No webcam was detected on this device. Connect a camera and try again.";
  }
  if (name === "NotReadableError" || name === "TrackStartError") {
    return "Your webcam is currently in use by another application. Close other camera apps and retry.";
  }
  return err.message || "Unable to start webcam.";
}

export function getWarningMessage(eventType) {
  return WARNING_MESSAGES[eventType] || "Suspicious activity detected.";
}

export class LiveProctorEngine {
  constructor({
    videoEl,
    onStateChange = null,
    onViolation = null,
    onRecoveryProgress = null,
    onCameraTechnicalIssue = null,
    recoveryDurationMs = 10000,
  }) {
    this.videoEl = videoEl;
    this.onStateChange = onStateChange;
    this.onViolation = onViolation;
    this.onRecoveryProgress = onRecoveryProgress;
    this.onCameraTechnicalIssue = onCameraTechnicalIssue;
    this.recoveryDurationMs = Math.max(2000, Number(recoveryDurationMs) || 10000);

    this.stream = null;
    this.videoTrack = null;
    this.faceLandmarker = null;
    this.cocoModel = null;
    this.modelsReady = false;
    this.phoneModelReady = false;
    this.phoneModelError = "";
    this.modelError = "";

    this.monitoringActive = false;
    this.isLocked = false;
    this.isReattaching = false;
    this._isDetectingObjects = false;
    this.disposed = false;
    this.phoneMinScore = 0.35;
    this.rafId = null;
    this.phoneTimerId = null;
    this.lastVideoTime = -1;
    this.lastFaceCheckAt = 0;

    // Live detection state
    this.cameraConnected = false;
    this.faceCount = 0;
    this.faceStatus = "initializing"; // initializing | ok | no_face | multiple_faces | looking_away | blocked
    this.lookingAway = false;
    this.phoneVisible = false;

    // Sustained condition trackers & grace periods
    this.noFaceSince = null;
    this.multiFaceSince = null;
    this.lookingAwaySince = null;
    this.blockedSince = null;
    this.mutedSince = null;
    this.unreadySince = null;
    this.normalBehaviorSince = null;
    this.lastSuspiciousAt = -Infinity;
    this.lastNosePos = null;
    this.movementTimestamps = [];
    this.lastEventSentAt = new Map();

    // Offscreen canvas for frame luminance / covered-camera detection
    this.lumaCanvas = document.createElement("canvas");
    this.lumaCanvas.width = 32;
    this.lumaCanvas.height = 24;
    this.lumaCtx = this.lumaCanvas.getContext("2d", { willReadFrequently: true });
    this.lastLumaCheckAt = 0;

    // Security listeners
    this._securityBound = false;
    this._onVisibility = this._handleVisibilityChange.bind(this);
    this._onBlur = this._handleWindowBlur.bind(this);
    this._onFullscreen = this._handleFullscreenChange.bind(this);
  }

  captureEvidenceDataUrl(maxWidth = 320, quality = 0.65) {
    try {
      const video = this.videoEl;
      if (!video || !video.videoWidth || !video.videoHeight || video.readyState < 2) {
        return null;
      }
      const scale = Math.min(1, maxWidth / video.videoWidth);
      const w = Math.max(1, Math.round(video.videoWidth * scale));
      const h = Math.max(1, Math.round(video.videoHeight * scale));
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext("2d");
      if (!ctx) return null;
      ctx.drawImage(video, 0, 0, w, h);
      return canvas.toDataURL("image/jpeg", quality);
    } catch {
      return null;
    }
  }

  _resetConditionTimers() {
    this.lastVideoTime = -1;
    this.noFaceSince = null;
    this.multiFaceSince = null;
    this.lookingAwaySince = null;
    this.blockedSince = null;
    this.mutedSince = null;
    this.unreadySince = null;
    this.lastNosePos = null;
    this.movementTimestamps = [];
  }

  _bindTrackListeners(track) {
    if (!track) return;
    track.onended = () => {
      if (this.disposed) return;
      this.cameraConnected = false;
      this.faceStatus = "blocked";
      this._emitState();
      if (this.monitoringActive) {
        this._triggerViolation("camera_interrupted", 3, "Webcam track ended or disconnected.");
      }
    };
    track.onmute = () => {
      if (this.disposed) return;
      if (!this.mutedSince) this.mutedSince = performance.now();
    };
    track.onunmute = () => {
      if (this.disposed) return;
      this.mutedSince = null;
      this.blockedSince = null;
      this.cameraConnected = this._isStreamHealthy();
      if (this.cameraConnected && this.faceStatus === "blocked") {
        this.faceStatus = "initializing";
      }
      this._emitState();
    };
  }

  _isStreamHealthy() {
    if (!this.stream || !this.stream.active) return false;
    const track = this.videoTrack || this.stream.getVideoTracks?.()[0];
    if (!track || track.readyState !== "live") return false;
    return true;
  }

  _isVideoReady(video) {
    return Boolean(
      video &&
        video.srcObject === this.stream &&
        video.readyState >= 2 &&
        video.videoWidth > 0 &&
        video.videoHeight > 0
    );
  }

  async _waitForVideoReady(video, timeoutMs = 4000) {
    if (!video || this.disposed) return;
    if (this._isVideoReady(video)) return;

    await new Promise((resolve) => {
      let settled = false;
      const done = () => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        video.removeEventListener("loadeddata", onReady);
        video.removeEventListener("playing", onReady);
        video.removeEventListener("canplay", onReady);
        resolve();
      };
      const onReady = () => {
        if (this._isVideoReady(video)) done();
      };
      const timer = setTimeout(done, timeoutMs);
      video.addEventListener("loadeddata", onReady);
      video.addEventListener("playing", onReady);
      video.addEventListener("canplay", onReady);
    });
  }

  async initCameraAndModels() {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error("Webcam access requires HTTPS or localhost in a supported browser.");
    }

    // Reuse existing healthy stream if already acquired
    if (!this._isStreamHealthy()) {
      try {
        this.stream = await navigator.mediaDevices.getUserMedia({
          video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: "user" },
          audio: false,
        });
      } catch (err) {
        throw new Error(describeCameraError(err));
      }
    }

    if (this.disposed) {
      this._stopStream();
      return;
    }

    this.videoTrack = this.stream.getVideoTracks()[0] || null;
    this._bindTrackListeners(this.videoTrack);

    this.videoEl.srcObject = this.stream;
    this.videoEl.muted = true;
    this.videoEl.playsInline = true;
    await this.videoEl.play().catch(() => {});
    await this._waitForVideoReady(this.videoEl);

    this.cameraConnected = this._isStreamHealthy();
    this._emitState();

    // Initialize MediaPipe FaceLandmarker once per session
    try {
      if (!this.faceLandmarker) {
        this.faceLandmarker = await getFaceLandmarker();
      }
      this.modelsReady = true;
    } catch (err) {
      this.modelError = `Face detection model failed to load: ${err.message}`;
      this._emitState();
      throw new Error(this.modelError);
    }

    // Load COCO-SSD in background for phone detection (with retryable promise & error state)
    if (!this.cocoModel) {
      getCocoSsdModel()
        .then((model) => {
          if (!this.disposed) {
            this.cocoModel = model;
            this.phoneModelReady = true;
            this.phoneModelError = "";
            this._emitState();
          }
        })
        .catch((err) => {
          console.warn("[LearnMate Proctor] Phone detection model failed to load:", err);
          if (!this.disposed) {
            this.phoneModelReady = false;
            this.phoneModelError = err?.message || "Phone model failed to load";
            this._emitState();
          }
        });
    }

    this._startDetectionLoops();
  }

  async attachVideoElement(newVideoEl) {
    if (!newVideoEl || this.disposed) return;
    this.isReattaching = true;
    this._resetConditionTimers();
    this.videoEl = newVideoEl;

    if (this.stream) {
      if (this.videoEl.srcObject !== this.stream) {
        this.videoEl.srcObject = this.stream;
      }
      this.videoEl.muted = true;
      this.videoEl.playsInline = true;
      await this.videoEl.play().catch(() => {});
      await this._waitForVideoReady(this.videoEl, 4000);
    }

    this.cameraConnected = this._isStreamHealthy();
    if (this.cameraConnected && this.faceStatus === "blocked") {
      this.faceStatus = "ok";
    }
    this.isReattaching = false;
    this._emitState();
  }

  startExamMonitoring() {
    this.monitoringActive = true;
    this._resetConditionTimers();
    this._bindSecurityListeners();
    this._emitState();
  }

  _bindSecurityListeners() {
    if (this._securityBound) return;
    this._securityBound = true;
    document.addEventListener("visibilitychange", this._onVisibility);
    window.addEventListener("blur", this._onBlur);
    document.addEventListener("fullscreenchange", this._onFullscreen);
  }

  _unbindSecurityListeners() {
    if (!this._securityBound) return;
    this._securityBound = false;
    document.removeEventListener("visibilitychange", this._onVisibility);
    window.removeEventListener("blur", this._onBlur);
    document.removeEventListener("fullscreenchange", this._onFullscreen);
  }

  _handleVisibilityChange() {
    if (!this.monitoringActive || this.disposed) return;
    if (document.hidden) {
      this._triggerViolation("tab_switch", 1, "Student switched browser tabs or minimized window.");
    }
  }

  _handleWindowBlur() {
    if (!this.monitoringActive || this.disposed) return;
    if (!document.hidden) {
      this._triggerViolation("window_blur", 1, "Quiz window lost focus.");
    }
  }

  _handleFullscreenChange() {
    if (!this.monitoringActive || this.disposed) return;
    if (!document.fullscreenElement) {
      this._triggerViolation("fullscreen_exit", 1, "Student exited fullscreen exam mode.");
    }
  }

  _startDetectionLoops() {
    if (this.rafId) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    if (this.phoneTimerId) {
      clearInterval(this.phoneTimerId);
      this.phoneTimerId = null;
    }

    const tick = () => {
      if (this.disposed) return;
      const now = performance.now();
      if (now - this.lastFaceCheckAt >= 200) {
        this.lastFaceCheckAt = now;
        this._analyzeVideoFrame(now);
      }
      this.rafId = requestAnimationFrame(tick);
    };
    this.rafId = requestAnimationFrame(tick);

    this.phoneTimerId = setInterval(() => {
      if (!this.disposed && !this.isReattaching && this.monitoringActive && this.cocoModel && !this._isDetectingObjects) {
        this._detectObjects();
      }
    }, 700);
  }

  _checkCameraObstruction(now) {
    if (now - this.lastLumaCheckAt < 900) return false;
    this.lastLumaCheckAt = now;
    if (
      this.isReattaching ||
      !this._isStreamHealthy() ||
      !this._isVideoReady(this.videoEl) ||
      this.videoEl.paused
    ) {
      return false;
    }
    try {
      this.lumaCtx.drawImage(this.videoEl, 0, 0, 32, 24);
      const data = this.lumaCtx.getImageData(0, 0, 32, 24).data;
      let sum = 0;
      let sumSq = 0;
      const count = 32 * 24;
      for (let i = 0; i < data.length; i += 4) {
        const luma = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
        sum += luma;
        sumSq += luma * luma;
      }
      const mean = sum / count;
      const variance = sumSq / count - mean * mean;
      return mean < 6 && variance < 3;
    } catch {
      return false;
    }
  }

  _analyzeVideoFrame(now) {
    if (this.isReattaching || !this.videoEl || !this.faceLandmarker) return;

    // 1. Authoritative stream & track health check
    if (!this._isStreamHealthy()) {
      this.cameraConnected = false;
      this.faceStatus = "blocked";
      this._emitState();
      if (this.monitoringActive) {
        this._triggerViolation("camera_interrupted", 2, "Camera stream or track is no longer live.");
      }
      return;
    }

    // 2. Track mute grace period (3s) so transient mute events on DOM/fullscreen transitions don't false-fire
    const track = this.videoTrack || this.stream.getVideoTracks?.()[0];
    if (track?.muted) {
      if (!this.mutedSince) this.mutedSince = now;
      if (now - this.mutedSince >= 3000) {
        this.cameraConnected = false;
        this.faceStatus = "blocked";
        this._emitState();
        if (this.monitoringActive) {
          this._triggerViolation("camera_interrupted", (now - this.mutedSince) / 1000, "Webcam track muted.");
        }
        return;
      }
    } else {
      this.mutedSince = null;
    }

    // 3. Wait gracefully if the video element is temporarily buffering/paused
    if (!this._isVideoReady(this.videoEl)) {
      if (!this.unreadySince) this.unreadySince = now;
      if (this.videoEl.paused && this.videoEl.srcObject === this.stream) {
        this.videoEl.play().catch(() => {});
      }
      if (now - this.unreadySince >= 4000) {
        this.cameraConnected = false;
        this.faceStatus = "blocked";
        this._emitState();
        if (this.monitoringActive) {
          this._triggerViolation("camera_interrupted", (now - this.unreadySince) / 1000, "Video element failed to render frames.");
        }
      }
      return;
    }
    this.unreadySince = null;
    this.cameraConnected = true;

    // 4. Check for physically covered / black lens (3.5s grace period)
    const blocked = this._checkCameraObstruction(now);
    if (blocked) {
      if (!this.blockedSince) this.blockedSince = now;
      if (now - this.blockedSince >= 3500) {
        this.faceStatus = "blocked";
        this._emitState();
        if (this.monitoringActive) {
          this._triggerViolation(
            "camera_interrupted",
            (now - this.blockedSince) / 1000,
            "Camera lens appears covered or dark."
          );
        }
        return;
      }
    } else {
      this.blockedSince = null;
    }

    if (this.videoEl.currentTime === this.lastVideoTime) {
      return;
    }
    this.lastVideoTime = this.videoEl.currentTime;

    let result;
    try {
      result = this.faceLandmarker.detectForVideo(this.videoEl, now);
    } catch {
      return;
    }

    const faces = result?.faceLandmarks || [];
    this.faceCount = faces.length;

    if (faces.length === 0) {
      this.lookingAway = false;
      this.multiFaceSince = null;
      this.lookingAwaySince = null;
      this.faceStatus = "no_face";
      if (!this.noFaceSince) this.noFaceSince = now;
      if (this.monitoringActive && now - this.noFaceSince >= 3000) {
        this._triggerViolation(
          "no_face",
          (now - this.noFaceSince) / 1000,
          "No human face detected in camera frame."
        );
      }
      this._emitState();
      this._evaluateRecovery(now);
      return;
    }

    // Face detected -> immediately reset noFaceSince
    this.noFaceSince = null;

    if (faces.length > 1) {
      this.faceStatus = "multiple_faces";
      if (!this.multiFaceSince) this.multiFaceSince = now;
      if (this.monitoringActive && now - this.multiFaceSince >= 1500) {
        this._triggerViolation(
          "multiple_faces",
          (now - this.multiFaceSince) / 1000,
          `${faces.length} faces detected in webcam frame.`
        );
      }
      this._emitState();
      this._evaluateRecovery(now);
      return;
    }

    this.multiFaceSince = null;

    // Single face: estimate head orientation (yaw / pitch) & head movement
    const lm = faces[0];
    const nose = lm[1];
    const leftEdge = lm[234];
    const rightEdge = lm[454];
    const forehead = lm[10];
    const chin = lm[152];

    const faceWidth = Math.max(0.01, Math.abs(rightEdge.x - leftEdge.x));
    const faceHeight = Math.max(0.01, Math.abs(chin.y - forehead.y));
    const midX = (leftEdge.x + rightEdge.x) / 2;
    const midY = (forehead.y + chin.y) / 2;
    const yawOffset = Math.abs(nose.x - midX) / faceWidth;
    const pitchOffset = Math.abs(nose.y - midY) / faceHeight;

    const isLookingAway = yawOffset > 0.24 || pitchOffset > 0.25;
    this.lookingAway = isLookingAway;

    if (isLookingAway) {
      this.faceStatus = "looking_away";
      if (!this.lookingAwaySince) this.lookingAwaySince = now;
      if (this.monitoringActive && now - this.lookingAwaySince >= 2200) {
        this._triggerViolation(
          "looking_away",
          (now - this.lookingAwaySince) / 1000,
          `Head turned away (yaw=${yawOffset.toFixed(2)}, pitch=${pitchOffset.toFixed(2)}).`
        );
      }
    } else {
      this.lookingAwaySince = null;
      this.faceStatus = "ok";
    }

    // Track rapid/repeated head movement
    if (this.lastNosePos && this.monitoringActive) {
      const dx = nose.x - this.lastNosePos.x;
      const dy = nose.y - this.lastNosePos.y;
      const dist = Math.hypot(dx, dy);
      if (dist > 0.065) {
        this.movementTimestamps.push(now);
        this.movementTimestamps = this.movementTimestamps.filter((t) => now - t <= 6000);
        if (this.movementTimestamps.length >= 4) {
          this.movementTimestamps = [];
          this._triggerViolation(
            "suspicious_movement",
            2.0,
            "Repeated rapid head movements detected."
          );
        }
      }
    }
    this.lastNosePos = { x: nose.x, y: nose.y };
    this._emitState();
    this._evaluateRecovery(now);
  }

  setLocked(locked) {
    this.isLocked = Boolean(locked);
    this.normalBehaviorSince = null;
    if (this.onRecoveryProgress && this.isLocked) {
      this.onRecoveryProgress({
        elapsedMs: 0,
        requiredMs: this.recoveryDurationMs,
        readyToUnlock: false,
      });
    }
  }

  _evaluateRecovery(now = performance.now()) {
    if (!this.isLocked || !this.monitoringActive || this.disposed) return;

    const isNormalNow =
      this.cameraConnected &&
      this._isStreamHealthy() &&
      this._isVideoReady(this.videoEl) &&
      this.faceCount === 1 &&
      this.faceStatus === "ok" &&
      !this.phoneVisible &&
      !document.hidden &&
      now - this.lastSuspiciousAt > 1000;

    if (isNormalNow) {
      if (!this.normalBehaviorSince) {
        this.normalBehaviorSince = now;
      }
      const elapsedMs = now - this.normalBehaviorSince;
      if (this.onRecoveryProgress) {
        this.onRecoveryProgress({
          elapsedMs,
          requiredMs: this.recoveryDurationMs,
          readyToUnlock: elapsedMs >= this.recoveryDurationMs,
        });
      }
    } else {
      this.normalBehaviorSince = null;
      if (this.onRecoveryProgress) {
        this.onRecoveryProgress({
          elapsedMs: 0,
          requiredMs: this.recoveryDurationMs,
          readyToUnlock: false,
        });
      }
    }
  }

  async _detectObjects() {
    if (this._isDetectingObjects || !this.cocoModel || !this._isVideoReady(this.videoEl)) return;
    this._isDetectingObjects = true;
    try {
      // Request up to 20 boxes so room objects (person/chair/laptop) don't crowd out cell phone
      const predictions = await this.cocoModel.detect(this.videoEl, 20, this.phoneMinScore);
      const phone = predictions.find(
        (p) =>
          (p.class === "cell phone" || p.class === "mobile phone") &&
          Number(p.score || 0) >= this.phoneMinScore
      );
      const wasPhoneVisible = this.phoneVisible;
      this.phoneVisible = Boolean(phone);
      if (phone) {
        this._triggerViolation(
          "phone_detected",
          1.5,
          `Mobile phone detected (${Math.round(phone.score * 100)}% confidence).`
        );
      }
      if (wasPhoneVisible !== this.phoneVisible) {
        this._emitState();
      }
      if (this.isLocked) {
        this._evaluateRecovery(performance.now());
      }
    } catch (err) {
      console.warn("[LearnMate Proctor] Object detection frame error:", err);
    } finally {
      this._isDetectingObjects = false;
    }
  }

  _triggerViolation(eventType, durationSeconds = 0, details = "") {
    if (!this.monitoringActive || this.disposed) return;
    const perfNow = performance.now();
    if (eventType === "camera_interrupted") {
      this.normalBehaviorSince = null;
      if (this.onCameraTechnicalIssue) {
        this.onCameraTechnicalIssue({
          event_type: eventType,
          duration_seconds: Math.round(durationSeconds * 10) / 10,
          details,
          message: getWarningMessage(eventType),
        });
      }
    } else {
      this.lastSuspiciousAt = perfNow;
      this.normalBehaviorSince = null;
      if (this.isLocked) {
        this._evaluateRecovery(perfNow);
      }
    }

    const now = Date.now();
    const cooldownMs = eventType === "tab_switch" || eventType === "fullscreen_exit" ? 3000 : 10000;
    const lastSent = this.lastEventSentAt.get(eventType) || 0;
    if (now - lastSent < cooldownMs) return;
    this.lastEventSentAt.set(eventType, now);

    if (this.onViolation) {
      this.onViolation({
        event_type: eventType,
        duration_seconds: Math.round(durationSeconds * 10) / 10,
        details,
        message: getWarningMessage(eventType),
        isTechnicalIssue: eventType === "camera_interrupted",
      });
    }
  }

  _emitState() {
    if (this.onStateChange && !this.disposed) {
      this.onStateChange({
        cameraConnected: this.cameraConnected,
        faceCount: this.faceCount,
        faceStatus: this.faceStatus,
        lookingAway: this.lookingAway,
        phoneVisible: this.phoneVisible,
        modelsReady: this.modelsReady,
        phoneModelReady: this.phoneModelReady,
        phoneModelError: this.phoneModelError,
        modelError: this.modelError,
      });
    }
  }

  _stopStream() {
    if (this.stream) {
      this.stream.getTracks().forEach((track) => {
        track.onended = null;
        track.onmute = null;
        track.onunmute = null;
        track.stop();
      });
      this.stream = null;
    }
    this.videoTrack = null;
    if (this.videoEl) {
      this.videoEl.srcObject = null;
    }
  }

  stop() {
    this.disposed = true;
    this.monitoringActive = false;
    this.isReattaching = false;
    if (this.rafId) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    if (this.phoneTimerId) {
      clearInterval(this.phoneTimerId);
      this.phoneTimerId = null;
    }
    this._unbindSecurityListeners();
    this._stopStream();
  }
}
