from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


# --- Structured Gemini AI Output Validation Schemas ---


class AIPlanModule(BaseModel):
    title: str = Field(..., min_length=2, max_length=160)
    summary: str = Field(..., min_length=5, max_length=500)
    content: str = Field(..., min_length=10, max_length=3000)
    topic_tag: str = Field(..., min_length=2, max_length=120)


class AILearningPlanOutput(BaseModel):
    modules: list[AIPlanModule] = Field(..., min_length=2, max_length=6)


class AICitation(BaseModel):
    material_id: int | None = None
    title: str = ""
    page_number: int | None = None
    excerpt: str = ""


class AITutorOutput(BaseModel):
    answer: str = Field(..., min_length=10)
    grounding_type: Literal["document_grounded", "general_knowledge", "insufficient_material"] = "general_knowledge"
    citations: list[AICitation] = Field(default_factory=list)
    follow_up_questions: list[str] = Field(default_factory=list, max_length=5)


class AISectionSummaryOutput(BaseModel):
    section_title: str = Field(..., min_length=1, max_length=180)
    summary: str = Field(..., min_length=10)
    definitions: list[str] = Field(default_factory=list)
    key_points: list[str] = Field(default_factory=list)
    formulas: list[str] = Field(default_factory=list)


class AISummaryOutput(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    short_summary: str = Field(..., min_length=10)
    detailed_summary: str = Field(..., min_length=15)
    chapter_summaries: list[dict[str, str]] = Field(default_factory=list)
    definitions: list[str] = Field(default_factory=list)
    key_points: list[str] = Field(default_factory=list)
    formulas: list[str] = Field(default_factory=list)
    exam_notes: list[str] = Field(default_factory=list)


class AIQuizQuestion(BaseModel):
    question_type: Literal["mcq", "short_answer", "descriptive"] = "mcq"
    question: str = Field(..., min_length=5)
    options: list[str] = Field(default_factory=list)
    correct_index: int | None = Field(default=None, ge=0, le=3)
    expected_answer: str = ""
    key_points: list[str] = Field(default_factory=list)
    explanation: str = ""
    source_reference: str = ""


class AIQuizOutput(BaseModel):
    questions: list[AIQuizQuestion] = Field(..., min_length=1, max_length=15)


class AITextGradeOutput(BaseModel):
    score_fraction: float = Field(..., ge=0.0, le=1.0)
    is_correct: bool
    feedback: str = Field(..., min_length=3)


class AIRevisionTaskItem(BaseModel):
    subject: str = Field(..., min_length=1, max_length=120)
    topic: str = Field(..., min_length=1, max_length=160)
    scheduled_date: str = Field(..., min_length=8, max_length=20)
    duration_minutes: int = Field(..., ge=10, le=480)
    priority: Literal["high", "medium", "low"] = "medium"
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    suggested_activity: str = Field(..., min_length=3, max_length=400)


class AIRevisionPlanOutput(BaseModel):
    tasks: list[AIRevisionTaskItem] = Field(..., min_length=1, max_length=80)


class AIFlashcardItem(BaseModel):
    front: str = Field(..., min_length=3, max_length=500)
    back: str = Field(..., min_length=3, max_length=1200)
    hint: str = Field(default="", max_length=300)
    topic: str = Field(default="", max_length=120)


class AIFlashcardsOutput(BaseModel):
    flashcards: list[AIFlashcardItem] = Field(..., min_length=1, max_length=30)


class AIRecommendationsOutput(BaseModel):
    recommendations: list[str] = Field(..., min_length=1, max_length=6)
    focus_summary: str = Field(..., min_length=5)


# --- API Request Schemas ---


class TutorAskRequest(BaseModel):
    conversation_id: int | None = None
    material_id: int | None = None
    plan_id: int | None = None
    subject: str = Field(default="", max_length=120)
    topic: str = Field(default="", max_length=160)
    message: str = Field(..., min_length=1, max_length=2000)
    explanation_mode: Literal[
        "simple", "step_by_step", "real_world", "beginner", "exam_oriented"
    ] = "simple"
    language: str = Field(default="en", min_length=2, max_length=12)
    allow_offline_fallback: bool = False


class SummaryGenerateRequest(BaseModel):
    material_id: int = Field(..., ge=1)
    summary_type: Literal["short", "detailed", "chapter_wise", "exam_notes", "full"] = "detailed"
    language: str = Field(default="en", min_length=2, max_length=12)
    allow_offline_fallback: bool = False


class PracticeQuizGenerateRequest(BaseModel):
    topic_tag: str = Field(default="", max_length=120)
    material_id: int | None = Field(default=None, ge=1)
    plan_id: int | None = Field(default=None, ge=1)
    module_id: int | None = Field(default=None, ge=1)
    level: str = Field(default="Beginner", max_length=40)
    question_type: Literal["mcq", "short_answer", "descriptive", "mixed"] = "mcq"
    count: int = Field(default=5, ge=1, le=12)
    mode: str = Field(default="practice", max_length=40)
    time_limit_seconds: int = Field(default=0, ge=0, le=3600)
    language: str = Field(default="en", min_length=2, max_length=12)
    allow_offline_fallback: bool = False


class PracticeAnswerItem(BaseModel):
    question_index: int = Field(..., ge=0)
    selected_index: int | None = Field(default=None, ge=-1, le=3)
    text_answer: str = Field(default="", max_length=3000)


class PracticeQuizSubmitRequest(BaseModel):
    quiz_id: int | None = Field(default=None, ge=1)
    plan_id: int | None = None
    module_id: int | None = None
    topic_tag: str = Field(default="", max_length=120)
    mode: str = Field(default="practice", max_length=40)
    challenged_friend_id: int | None = None
    duration_seconds: int = Field(default=0, ge=0, le=7200)
    answers: list[PracticeAnswerItem] = Field(default_factory=list)
    # Legacy fallback compatibility fields
    questions: list[dict[str, Any]] = Field(default_factory=list)
    legacy_answers: list[int] = Field(default_factory=list)


class RevisionTopicInput(BaseModel):
    subject: str = Field(..., min_length=1, max_length=120)
    chapters: list[str] = Field(..., min_length=1, max_length=30)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    completed_chapters: list[str] = Field(default_factory=list)


class RevisionPlanGenerateRequest(BaseModel):
    title: str = Field(default="Exam Revision Plan", min_length=2, max_length=160)
    exam_date: str = Field(..., min_length=8, max_length=20)
    daily_hours: float = Field(default=2.0, gt=0.25, le=12.0)
    preferred_session_minutes: int = Field(default=45, ge=15, le=180)
    topics: list[RevisionTopicInput] = Field(..., min_length=1, max_length=12)
    language: str = Field(default="en", min_length=2, max_length=12)
    allow_offline_fallback: bool = False


class RevisionTaskUpdateRequest(BaseModel):
    completed: bool | None = None
    scheduled_date: str | None = Field(default=None, max_length=20)
    duration_minutes: int | None = Field(default=None, ge=10, le=480)
    priority: Literal["high", "medium", "low"] | None = None


class FlashcardGenerateRequest(BaseModel):
    material_id: int | None = Field(default=None, ge=1)
    subject: str = Field(default="General", max_length=120)
    topic: str = Field(default="", max_length=160)
    count: int = Field(default=6, ge=1, le=20)
    language: str = Field(default="en", min_length=2, max_length=12)
    allow_offline_fallback: bool = False


class FlashcardCreateRequest(BaseModel):
    material_id: int | None = Field(default=None, ge=1)
    subject: str = Field(default="General", min_length=1, max_length=120)
    topic: str = Field(..., min_length=1, max_length=160)
    front: str = Field(..., min_length=2, max_length=500)
    back: str = Field(..., min_length=2, max_length=1200)
    hint: str = Field(default="", max_length=300)


class FlashcardReviewRequest(BaseModel):
    rating: Literal["hard", "medium", "easy"]


class StudentPreferencesUpdate(BaseModel):
    preferred_language: str | None = Field(default=None, min_length=2, max_length=12)
    daily_study_goal_minutes: int | None = Field(default=None, ge=10, le=720)

    @field_validator("preferred_language")
    @classmethod
    def normalize_lang(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return v.strip().lower()


# --- Live Quiz Proctoring Schemas ---


PROCTOR_EVENT_TYPES = {
    "no_face",
    "multiple_faces",
    "looking_away",
    "phone_detected",
    "suspicious_movement",
    "camera_interrupted",
    "tab_switch",
    "window_blur",
    "fullscreen_exit",
}


class ProctorSessionStartRequest(BaseModel):
    quiz_id: int = Field(ge=1)
    camera_verified: bool = False


class ProctorEventCreateRequest(BaseModel):
    event_type: str = Field(min_length=2, max_length=40)
    duration_seconds: float = Field(default=0.0, ge=0.0, le=3600.0)
    details: str = Field(default="", max_length=400)
    screenshot_base64: str | None = Field(default=None, max_length=700000)

    @field_validator("event_type")
    @classmethod
    def check_event_type(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if cleaned not in PROCTOR_EVENT_TYPES:
            raise ValueError(f"Unsupported proctoring event type: {cleaned}")
        return cleaned


class ProctorAutosaveRequest(BaseModel):
    answers: list[PracticeAnswerItem] = Field(default_factory=list)
    elapsed_seconds: int = Field(default=0, ge=0, le=86400)
    remaining_seconds: int | None = Field(default=None, ge=0, le=86400)


class ProctorLockRequest(BaseModel):
    reason: str = Field(default="", max_length=400)
    details: str = Field(default="", max_length=400)


class ProctorUnlockRequest(BaseModel):
    details: str = Field(
        default="Normal exam behavior restored for 10 continuous seconds.",
        max_length=400,
    )


class ProctorHeartbeatRequest(BaseModel):
    normal_behavior: bool = False
    camera_connected: bool = False
    face_count: int = Field(default=0, ge=0, le=20)
    face_status: str = Field(default="initializing", max_length=40)
    phone_visible: bool = False
    tab_visible: bool = True


class ProctorCompleteRequest(BaseModel):
    attempt_id: int | None = Field(default=None, ge=1)
    status: str = Field(default="completed")

    @field_validator("status")
    @classmethod
    def check_status(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if cleaned not in {"completed", "abandoned"}:
            raise ValueError("status must be 'completed' or 'abandoned'")
        return cleaned


class ProctorReviewRequest(BaseModel):
    review_status: str
    review_notes: str = Field(default="", max_length=1000)

    @field_validator("review_status")
    @classmethod
    def check_review_status(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if cleaned not in {"pending", "cleared", "flagged_confirmed"}:
            raise ValueError("review_status must be pending, cleared, or flagged_confirmed")
        return cleaned


class ProctorAdminActionRequest(BaseModel):
    reason: str = Field(default="", max_length=400)


class ExamRoomQuestionInput(BaseModel):
    question_type: Literal["mcq", "short_answer", "descriptive"] = "mcq"
    question: str = Field(..., min_length=3, max_length=2000)
    options: list[str] = Field(default_factory=list)
    correct_index: int | None = Field(default=None, ge=0, le=3)
    expected_answer: str = Field(default="", max_length=2000)
    key_points: list[str] = Field(default_factory=list)
    explanation: str = Field(default="", max_length=1500)


class ExamRoomCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=160)
    description: str = Field(default="", max_length=1000)
    instructions: str = Field(
        default="Keep your webcam enabled, remain visible in frame, and do not switch tabs or use external devices.",
        max_length=2000,
    )
    source_type: Literal["independent", "existing_quiz"] = "independent"
    source_quiz_id: int | None = Field(default=None, ge=1)
    source_arena_room_id: int | None = Field(default=None, ge=1)
    topic_tag: str = Field(default="General", max_length=120)
    difficulty: str = Field(default="Intermediate", max_length=40)
    duration_minutes: int = Field(default=30, ge=1, le=240)
    scheduled_start_at: str | None = Field(default=None, max_length=40)
    scheduled_end_at: str | None = Field(default=None, max_length=40)
    proctoring_enabled: bool = True
    require_webcam: bool = True
    allow_late_join: bool = True
    questions: list[ExamRoomQuestionInput] = Field(default_factory=list)


class ExamRoomJoinRequest(BaseModel):
    room_code: str = Field(..., min_length=3, max_length=16)


class ExamRoomStartAttemptRequest(BaseModel):
    camera_verified: bool = False


class ExamRoomSubmitRequest(BaseModel):
    answers: list[PracticeAnswerItem] = Field(default_factory=list)
    duration_seconds: int = Field(default=0, ge=0, le=86400)

