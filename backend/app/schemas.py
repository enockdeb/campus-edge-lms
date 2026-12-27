from datetime import datetime
from typing import Dict, List, Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ConfigMixin:
    model_config = ConfigDict(from_attributes=True)


# -------------------------
# Auth / Users
# -------------------------
class UserCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    role: str = Field(default="student", pattern="^(student|instructor|admin|parent)$")


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserOut(ConfigMixin, BaseModel):
    id: int
    name: str
    email: EmailStr
    role: str
    bio: str = ""
    is_active: bool = True
    mfa_enabled: bool = False
    created_at: datetime


class Token(BaseModel):
    access_token: str = ""
    token_type: str = "bearer"
    user: Optional[UserOut] = None
    mfa_required: bool = False
    mfa_token: str = ""


class AdminUserUpdate(BaseModel):
    role: Optional[str] = Field(None, pattern="^(student|instructor|admin|parent)$")
    is_active: Optional[bool] = None
    name: Optional[str] = Field(None, min_length=2, max_length=120)


class AdminUserOut(UserOut):
    course_count: int = 0
    enrollment_count: int = 0


# -------------------------
# Courses & Lessons
# -------------------------
class LessonBase(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = ""
    video_url: str = ""
    order: int = 1
    duration_minutes: int = Field(default=10, ge=1)


class LessonCreate(LessonBase):
    pass


class LessonUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    content: Optional[str] = None
    video_url: Optional[str] = None
    order: Optional[int] = None
    duration_minutes: Optional[int] = Field(None, ge=1)


class LessonOut(ConfigMixin, LessonBase):
    id: int
    course_id: int
    created_at: datetime


class CourseBase(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    category: str = "General"
    level: str = "Beginner"
    thumbnail_url: str = ""
    published: bool = True


class CourseCreate(CourseBase):
    pass


class CourseUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = None
    category: Optional[str] = None
    level: Optional[str] = None
    thumbnail_url: Optional[str] = None
    published: Optional[bool] = None


class CourseOut(ConfigMixin, CourseBase):
    id: int
    instructor_id: int
    instructor_name: str = ""
    lessons_count: int = 0
    enrolled_count: int = 0
    total_duration_minutes: int = 0
    quiz_count: int = 0
    assignment_count: int = 0
    rating: Optional[float] = None
    review_count: int = 0
    created_at: datetime
    updated_at: datetime


class CourseDetail(CourseOut):
    lessons: List[LessonOut] = []


class EnrollmentOut(ConfigMixin, BaseModel):
    id: int
    user_id: int
    course_id: int
    enrolled_at: datetime
    course: Optional[CourseOut] = None


class ProgressUpdate(BaseModel):
    completed: bool = True


class LessonProgressOut(BaseModel):
    lesson_id: int
    completed: bool
    completed_at: Optional[datetime] = None


class CourseProgressOut(BaseModel):
    course_id: int
    total_lessons: int
    completed_lessons: int
    percent: float
    lessons: List[LessonProgressOut] = []


# -------------------------
# Announcements & Discussions
# -------------------------
class AnnouncementCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = ""
    pinned: bool = False


class AnnouncementUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    body: Optional[str] = None
    pinned: Optional[bool] = None


class AnnouncementOut(ConfigMixin, BaseModel):
    id: int
    course_id: int
    author_id: int
    author_name: str = ""
    title: str
    body: str
    pinned: bool
    created_at: datetime


class DiscussionCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1)


class DiscussionUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    body: Optional[str] = Field(None, min_length=1)


class ReplyCreate(BaseModel):
    body: str = Field(min_length=1)


class DiscussionReplyOut(ConfigMixin, BaseModel):
    id: int
    discussion_id: int
    author_id: int
    author_name: str = ""
    body: str
    created_at: datetime


class DiscussionOut(ConfigMixin, BaseModel):
    id: int
    course_id: int
    author_id: int
    author_name: str = ""
    title: str
    body: str
    created_at: datetime
    updated_at: datetime
    replies: List[DiscussionReplyOut] = []


# -------------------------
# Quizzes
# -------------------------
class QuestionInput(BaseModel):
    prompt: str = Field(min_length=1)
    options: List[str] = Field(min_length=2, max_length=8)
    correct_index: int = Field(ge=0)
    points: int = Field(default=1, ge=1)
    order: int = 1


class QuestionOut(BaseModel):
    id: int
    quiz_id: int
    prompt: str
    options: List[str] = []
    correct_index: Optional[int] = None
    points: int
    order: int


class QuizBase(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    passing_score: float = Field(default=60.0, ge=0, le=100)
    published: bool = True


class QuizCreate(QuizBase):
    questions: List[QuestionInput] = []


class QuizUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = None
    passing_score: Optional[float] = Field(None, ge=0, le=100)
    published: Optional[bool] = None
    questions: Optional[List[QuestionInput]] = None


class QuizOut(QuizBase):
    id: int
    course_id: int
    questions_count: int = 0
    total_points: int = 0
    created_at: datetime


class QuizDetail(QuizOut):
    questions: List[QuestionOut] = []


class QuizSubmission(BaseModel):
    answers: Dict[str, int]  # question_id (as str) -> selected option index


class QuizAttemptOut(ConfigMixin, BaseModel):
    id: int
    quiz_id: int
    quiz_title: str = ""
    user_id: int
    user_name: str = ""
    score: float
    max_score: float
    percentage: float
    passed: bool
    answers: Dict[str, int] = {}
    submitted_at: datetime


# -------------------------
# Assignments
# -------------------------
class AssignmentBase(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    due_at: Optional[datetime] = None
    max_score: float = Field(default=100.0, gt=0)
    published: bool = True


class AssignmentCreate(AssignmentBase):
    pass


class AssignmentUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = None
    due_at: Optional[datetime] = None
    max_score: Optional[float] = Field(None, gt=0)
    published: Optional[bool] = None


class AssignmentOut(AssignmentBase):
    id: int
    course_id: int
    created_at: datetime


class SubmissionCreate(BaseModel):
    content: str = Field(min_length=1)
    attachment_url: str = ""


class SubmissionOut(ConfigMixin, BaseModel):
    id: int
    assignment_id: int
    assignment_title: str = ""
    user_id: int
    user_name: str = ""
    content: str
    attachment_url: str = ""
    submitted_at: datetime
    score: Optional[float] = None
    feedback: str = ""
    graded_at: Optional[datetime] = None
    graded_by_id: Optional[int] = None


class GradeSubmission(BaseModel):
    score: float = Field(ge=0)
    feedback: str = ""


# -------------------------
# Reviews
# -------------------------
class ReviewCreate(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = ""


class ReviewOut(ConfigMixin, BaseModel):
    id: int
    course_id: int
    user_id: int
    user_name: str = ""
    rating: int
    comment: str
    created_at: datetime
    updated_at: datetime


# -------------------------
# Certificates & Grades
# -------------------------
class CertificateOut(ConfigMixin, BaseModel):
    id: int
    user_id: int
    user_name: str = ""
    course_id: int
    course_title: str = ""
    instructor_name: str = ""
    code: str
    issued_at: datetime


class CertificateVerifyOut(BaseModel):
    valid: bool
    certificate: Optional[CertificateOut] = None


class GradebookRow(BaseModel):
    user_id: int
    user_name: str
    email: EmailStr
    lessons_percent: float
    quiz_average: Optional[float] = None
    assignment_average: Optional[float] = None
    overall_percent: float
    certificate_issued: bool = False


class CourseGradebookOut(BaseModel):
    course_id: int
    course_title: str
    rows: List[GradebookRow] = []


class StudentGradebookOut(BaseModel):
    course_id: int
    course_title: str
    lessons_percent: float
    completed_lessons: int
    total_lessons: int
    quiz_attempts: List[QuizAttemptOut] = []
    submissions: List[SubmissionOut] = []
    overall_percent: float
    certificate: Optional[CertificateOut] = None
    certificate_eligible: bool = False


# -------------------------
# Dashboard & Analytics
# -------------------------
class DashboardOut(BaseModel):
    user: UserOut
    enrolled_courses: int
    completed_lessons: int
    courses_taught: int = 0
    total_students: int = 0
    quizzes_passed: int = 0
    assignments_graded: int = 0
    certificates_earned: int = 0
    unread_announcements: int = 0
    unread_notifications: int = 0


class AnalyticsOut(BaseModel):
    total_users: int
    total_students: int
    total_instructors: int
    total_courses: int
    published_courses: int
    total_enrollments: int
    total_lessons: int
    total_quizzes: int
    total_assignments: int
    total_quiz_attempts: int
    total_submissions: int
    total_certificates: int
    average_course_rating: Optional[float] = None
    enrollments_by_category: List[Dict] = []
    recent_enrollments: List[Dict] = []

# -------------------------
# Calendar / Events
# -------------------------
class CourseEventBase(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    event_type: str = Field(default="event", pattern="^(lesson|live|deadline|exam|event|other)$")
    starts_at: datetime
    ends_at: Optional[datetime] = None
    location: str = ""
    meeting_url: str = ""


class CourseEventCreate(CourseEventBase):
    pass


class CourseEventUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = None
    event_type: Optional[str] = Field(None, pattern="^(lesson|live|deadline|exam|event|other)$")
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    location: Optional[str] = None
    meeting_url: Optional[str] = None


class CourseEventOut(ConfigMixin, CourseEventBase):
    id: int
    course_id: int
    course_title: str = ""
    created_by_id: Optional[int] = None
    created_by_name: str = ""
    created_at: datetime


# -------------------------
# Notifications
# -------------------------
class NotificationOut(ConfigMixin, BaseModel):
    id: int
    user_id: int
    title: str
    message: str = ""
    type: str
    link: str = ""
    is_read: bool
    created_at: datetime


class NotificationMarkRead(BaseModel):
    is_read: bool = True


# -------------------------
# Parent / Guardian
# -------------------------
class ParentLinkCreate(BaseModel):
    student_email: EmailStr
    relationship_label: str = Field(default="guardian", min_length=1, max_length=50)


class ParentLinkOut(ConfigMixin, BaseModel):
    id: int
    parent_id: int
    parent_name: str = ""
    parent_email: str = ""
    student_id: int
    student_name: str = ""
    student_email: str = ""
    relationship_label: str
    created_at: datetime


class ParentChildSummary(BaseModel):
    student: UserOut
    relationship_label: str
    enrollments: List[EnrollmentOut] = []
    certificates: List[CertificateOut] = []
    upcoming_events: List[CourseEventOut] = []


# -------------------------
# Messaging
# -------------------------
class MessageCreate(BaseModel):
    recipient_email: EmailStr
    subject: str = Field(default="", max_length=200)
    body: str = Field(min_length=1, max_length=5000)


class MessageOut(ConfigMixin, BaseModel):
    id: int
    sender_id: int
    sender_name: str = ""
    sender_email: str = ""
    recipient_id: int
    recipient_name: str = ""
    recipient_email: str = ""
    subject: str = ""
    body: str
    is_read: bool
    created_at: datetime


# -------------------------
# Audit / Settings
# -------------------------
class AuditLogOut(ConfigMixin, BaseModel):
    id: int
    user_id: Optional[int] = None
    user_name: str = ""
    user_email: str = ""
    action: str
    entity_type: str = ""
    entity_id: str = ""
    detail: str = ""
    ip_address: str = ""
    created_at: datetime


class PlatformSettingOut(BaseModel):
    key: str
    value: str = ""
    updated_at: Optional[datetime] = None


class PlatformSettingsUpdate(BaseModel):
    settings: Dict[str, str]


# -------------------------
# Password / MFA
# -------------------------
class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=6, max_length=128)


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str = Field(min_length=10)
    new_password: str = Field(min_length=6, max_length=128)


class MFASetupOut(BaseModel):
    secret: str
    otpauth_uri: str
    issuer: str


class MFAVerifyRequest(BaseModel):
    code: str = Field(min_length=6, max_length=10)


class MFALoginRequest(BaseModel):
    mfa_token: str
    code: str = Field(min_length=6, max_length=10)
