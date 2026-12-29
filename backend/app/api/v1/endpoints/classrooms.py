"""FastAPI endpoints for permanent student identity, teacher classrooms, and enrollment."""

from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status

from app.api.dependencies import (
    ActorContext,
    ActorRole,
    get_current_actor,
    get_db_manager,
    get_document_storage,
    require_student,
    require_teacher,
)
from app.document_processing import DocumentFormat, validate_document
from app.domain import ClassroomStatus
from app.persistence import (
    ClassroomRepository,
    DatabaseManager,
    LocalDocumentStorage,
    NotificationRepository,
    StudentProfileRepository,
)
from app.schemas.classroom_api import (
    ClassroomCreateRequest,
    ClassroomInvitationPreviewResponse,
    ClassroomJoinRequest,
    ClassroomJoinResponse,
    ClassroomListResponse,
    ClassroomMemberListResponse,
    ClassroomMemberResponse,
    ClassroomResponse,
    ClassroomStatusUpdateRequest,
    ClassroomUpdateRequest,
    StudentClassroomListResponse,
    StudentClassroomSummaryResponse,
    StudentIdentityUpdateRequest,
    StudentNotificationListResponse,
    StudentNotificationResponse,
    StudentProfileResponse,
    TeacherEnrollStudentRequest,
    TeacherStudentPreviewResponse,
)

router = APIRouter(tags=["Classrooms"])


# ---------------------------------------------------------------------------
# Student Permanent Identity
# ---------------------------------------------------------------------------


@router.get(
    "/students/me/profile",
    response_model=StudentProfileResponse,
    summary="Get or Initialize Permanent Student Identity",
)
def get_my_student_profile(
    display_name: str | None = Query(default=None, min_length=1, max_length=120),
    student: ActorContext = Depends(require_student),
    db: DatabaseManager = Depends(get_db_manager),
) -> StudentProfileResponse:
    """Return the student's permanent backend-assigned NYM ID (initializing once if new)."""
    repo = StudentProfileRepository(db)
    profile = repo.get_or_create_profile(
        student.actor_id,
        display_name=display_name or student.actor_id,
    )
    return StudentProfileResponse.from_domain(profile)


@router.put(
    "/students/me/profile",
    response_model=StudentProfileResponse,
    summary="Complete or Update Verified Student Identity",
)
def update_my_student_profile(
    payload: StudentIdentityUpdateRequest,
    student: ActorContext = Depends(require_student),
    db: DatabaseManager = Depends(get_db_manager),
) -> StudentProfileResponse:
    """Capture and validate required student identity (full name, roll number, class, academic year)."""
    repo = StudentProfileRepository(db)
    profile = repo.update_identity(
        student.actor_id,
        full_name=payload.full_name,
        roll_number=payload.roll_number,
        academic_level=payload.academic_level,
        class_name=payload.class_name,
        academic_year=payload.academic_year,
        section=payload.section,
        institution=payload.institution,
        admission_number=payload.admission_number,
        authenticated_email=student.email,
        photo_url=payload.photo_url,
    )
    return StudentProfileResponse.from_domain(profile)


@router.post(
    "/students/me/photo",
    response_model=StudentProfileResponse,
    summary="Upload or Replace Student Profile Photo (PNG/JPEG, Max 5MB)",
)
async def upload_my_student_photo(
    file: UploadFile = File(...),
    student: ActorContext = Depends(require_student),
    db: DatabaseManager = Depends(get_db_manager),
    storage: LocalDocumentStorage = Depends(get_document_storage),
) -> StudentProfileResponse:
    """Validate and persist a student profile photo inside server-controlled private storage."""
    raw_bytes = await file.read()
    safe_name = Path(file.filename or "avatar.png").name.strip() or "avatar.png"
    validation = validate_document(
        raw_bytes,
        filename=safe_name[:255],
        content_type=file.content_type,
        max_file_size_bytes=5 * 1024 * 1024,
        max_image_width=4096,
        max_image_height=4096,
        max_image_pixels=16_000_000,
    )
    if (
        not validation.is_valid
        or validation.detected_format not in (DocumentFormat.PNG, DocumentFormat.JPEG)
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Profile photo must be a valid PNG or JPEG image (max 5 MB).",
        )
    storage_key = storage.store(raw_bytes, validation.detected_format)
    repo = StudentProfileRepository(db)
    updated = repo.update_photo_storage_ref(student.actor_id, storage_ref=storage_key)
    return StudentProfileResponse.from_domain(updated)


@router.get(
    "/students/{student_profile_id}/photo",
    summary="Retrieve Student Profile Photo (Authorized Student or Teacher)",
)
def get_student_profile_photo(
    student_profile_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
    storage: LocalDocumentStorage = Depends(get_document_storage),
) -> Response:
    """Serve private profile photo bytes to the student themselves or an authenticated teacher."""
    profile = StudentProfileRepository(db).get_by_profile_id(student_profile_id)
    if profile is None or not profile.photo_storage_ref:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profile photo not found.",
        )
    if actor.role == ActorRole.STUDENT and profile.actor_id != actor.actor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access another student's profile photo.",
        )
    content = storage.retrieve(profile.photo_storage_ref)
    media_type = "image/png" if profile.photo_storage_ref.endswith(".png") else "image/jpeg"
    return Response(
        content=content,
        media_type=media_type,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=300"},
    )


@router.get(
    "/teacher/students/lookup",
    response_model=TeacherStudentPreviewResponse,
    summary="Lookup Student by Exact Student ID (Teacher Only)",
)
def lookup_student_by_id(
    student_id: str = Query(..., min_length=4, max_length=40),
    _teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> TeacherStudentPreviewResponse:
    """Exact lookup by Student ID (CLS-XXXXXXXX). Never exposes guardian email or private records."""
    profile = StudentProfileRepository(db).get_by_public_or_code(student_id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No student found matching that exact Student ID.",
        )
    guardian_ok = profile.guardian_verification_status == "guardian_verified"
    profile_ok = profile.is_identity_complete
    return TeacherStudentPreviewResponse(
        profile_id=profile.profile_id,
        public_student_id=profile.public_student_id,
        student_code=profile.student_code,
        full_name=profile.full_name or profile.display_name,
        roll_number=profile.roll_number,
        institution=profile.institution,
        academic_level=profile.academic_level,
        class_name=profile.class_name,
        section=profile.section,
        academic_year=profile.academic_year,
        photo_url=profile.photo_url,
        has_uploaded_photo=bool(profile.photo_storage_ref),
        guardian_verified=guardian_ok,
        is_profile_complete=profile_ok,
        can_be_enrolled=guardian_ok and profile_ok,
    )


@router.post(
    "/classrooms/{classroom_id}/enroll-student",
    response_model=ClassroomMemberResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Enroll Verified Student into Classroom by Student ID (Owning Teacher)",
)
def teacher_enroll_student(
    classroom_id: str,
    payload: TeacherEnrollStudentRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> ClassroomMemberResponse:
    """Owning teacher enrolls a guardian-verified, profile-complete student by Student ID."""
    repo = ClassroomRepository(db)
    _, _, membership = repo.enroll_student_by_teacher(
        classroom_id,
        teacher_id=teacher.actor_id,
        student_identifier=payload.student_id,
    )
    return ClassroomMemberResponse.from_domain(membership)


# ---------------------------------------------------------------------------
# Teacher Classroom Management
# ---------------------------------------------------------------------------


@router.post(
    "/classrooms",
    response_model=ClassroomResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Classroom (Teacher)",
)
def create_classroom(
    payload: ClassroomCreateRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> ClassroomResponse:
    """Create a new active classroom with an unpredictable invitation code."""
    repo = ClassroomRepository(db)
    classroom = repo.create_classroom(
        teacher_id=teacher.actor_id,
        teacher_name=payload.teacher_name or teacher.actor_id,
        name=payload.name,
        subject=payload.subject,
        grade_level=payload.grade_level,
        description=payload.description,
    )
    return ClassroomResponse.from_domain(classroom, student_count=0)


@router.get(
    "/classrooms",
    response_model=ClassroomListResponse,
    summary="List Teacher Classrooms",
)
def list_teacher_classrooms(
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> ClassroomListResponse:
    """List classrooms owned by the authenticated teacher."""
    repo = ClassroomRepository(db)
    pairs = repo.list_by_teacher(teacher.actor_id)
    return ClassroomListResponse(
        items=[
            ClassroomResponse.from_domain(cls, student_count=count)
            for cls, count in pairs
        ],
        total=len(pairs),
    )


@router.get(
    "/classrooms/invitations/{invitation_code}",
    response_model=ClassroomInvitationPreviewResponse,
    summary="Preview Classroom Invitation",
)
def preview_classroom_invitation(
    invitation_code: str,
    db: DatabaseManager = Depends(get_db_manager),
) -> ClassroomInvitationPreviewResponse:
    """Return safe public invitation metadata (no student PII or roster exposed)."""
    repo = ClassroomRepository(db)
    classroom = repo.get_by_invitation_code(invitation_code)
    if classroom is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Classroom invitation code is invalid.",
        )
    return ClassroomInvitationPreviewResponse(
        classroom_name=classroom.name,
        subject=classroom.subject,
        grade_level=classroom.grade_level,
        description=classroom.description,
        teacher_name=classroom.teacher_name,
        invitation_code=classroom.invitation_code,
        is_active=classroom.status == ClassroomStatus.ACTIVE,
    )


@router.post(
    "/classrooms/invitations/{invitation_code}/join",
    response_model=ClassroomJoinResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Join Classroom via Invitation Code (Student)",
)
def join_classroom(
    invitation_code: str,
    payload: ClassroomJoinRequest | None = None,
    student: ActorContext = Depends(require_student),
    db: DatabaseManager = Depends(get_db_manager),
) -> ClassroomJoinResponse:
    """Enroll the authenticated student in an active classroom using their permanent ID."""
    repo = ClassroomRepository(db)
    classroom, profile, membership = repo.enroll_student(
        invitation_code,
        student_actor_id=student.actor_id,
        student_display_name=(
            payload.display_name if payload and payload.display_name else student.actor_id
        ),
    )
    return ClassroomJoinResponse(
        classroom=StudentClassroomSummaryResponse(
            classroom_id=classroom.classroom_id,
            name=classroom.name,
            subject=classroom.subject,
            grade_level=classroom.grade_level,
            description=classroom.description,
            teacher_name=classroom.teacher_name,
            status=classroom.status,
            enrolled_at=membership.enrolled_at,
            membership_status=membership.status,
        ),
        student_profile=StudentProfileResponse.from_domain(profile),
        membership_id=membership.membership_id,
    )


@router.get(
    "/classrooms/{classroom_id}",
    response_model=ClassroomResponse,
    summary="Get Classroom Details (Owning Teacher)",
)
def get_classroom_details(
    classroom_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> ClassroomResponse:
    """Retrieve classroom details for the owning teacher."""
    repo = ClassroomRepository(db)
    classroom = repo.get_by_id(classroom_id)
    if classroom is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Classroom not found.",
        )
    if classroom.teacher_id != teacher.actor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access another teacher's classroom.",
        )
    members = repo.list_members(classroom_id)
    return ClassroomResponse.from_domain(classroom, student_count=len(members))


@router.patch(
    "/classrooms/{classroom_id}",
    response_model=ClassroomResponse,
    summary="Update Classroom Information (Owning Teacher)",
)
def update_classroom(
    classroom_id: str,
    payload: ClassroomUpdateRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> ClassroomResponse:
    """Update classroom name, subject, grade level, or description."""
    repo = ClassroomRepository(db)
    updated = repo.update_classroom(
        classroom_id,
        teacher_id=teacher.actor_id,
        name=payload.name,
        subject=payload.subject,
        grade_level=payload.grade_level,
        description=payload.description,
    )
    members = repo.list_members(classroom_id)
    return ClassroomResponse.from_domain(updated, student_count=len(members))


@router.patch(
    "/classrooms/{classroom_id}/status",
    response_model=ClassroomResponse,
    summary="Activate or Deactivate Classroom (Owning Teacher)",
)
def update_classroom_status(
    classroom_id: str,
    payload: ClassroomStatusUpdateRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> ClassroomResponse:
    """Activate or deactivate a classroom's enrollment acceptance."""
    repo = ClassroomRepository(db)
    updated = repo.set_status(
        classroom_id,
        teacher_id=teacher.actor_id,
        status=payload.status,
    )
    members = repo.list_members(classroom_id)
    return ClassroomResponse.from_domain(updated, student_count=len(members))


@router.post(
    "/classrooms/{classroom_id}/regenerate-code",
    response_model=ClassroomResponse,
    summary="Regenerate Classroom Invitation Code (Owning Teacher)",
)
def regenerate_classroom_code(
    classroom_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> ClassroomResponse:
    """Generate a fresh unpredictable invitation code for the classroom."""
    repo = ClassroomRepository(db)
    updated = repo.regenerate_invitation_code(
        classroom_id,
        teacher_id=teacher.actor_id,
    )
    members = repo.list_members(classroom_id)
    return ClassroomResponse.from_domain(updated, student_count=len(members))


@router.get(
    "/classrooms/{classroom_id}/members",
    response_model=ClassroomMemberListResponse,
    summary="List or Search Enrolled Students (Owning Teacher)",
)
def list_classroom_members(
    classroom_id: str,
    q: str | None = Query(default=None, max_length=120),
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> ClassroomMemberListResponse:
    """List enrolled students in a teacher's classroom, optionally filtering by name or NYM ID."""
    repo = ClassroomRepository(db)
    classroom = repo.get_by_id(classroom_id)
    if classroom is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Classroom not found.",
        )
    if classroom.teacher_id != teacher.actor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to view another teacher's classroom roster.",
        )
    members = repo.list_members(classroom_id, search=q)
    return ClassroomMemberListResponse(
        items=[ClassroomMemberResponse.from_domain(m) for m in members],
        total=len(members),
    )


# ---------------------------------------------------------------------------
# Student Classroom Memberships
# ---------------------------------------------------------------------------


@router.get(
    "/students/me/classrooms",
    response_model=StudentClassroomListResponse,
    summary="List My Enrolled Classrooms (Student)",
)
def list_my_classrooms(
    student: ActorContext = Depends(require_student),
    db: DatabaseManager = Depends(get_db_manager),
) -> StudentClassroomListResponse:
    """Return the authenticated student's permanent ID and enrolled classrooms only."""
    profile_repo = StudentProfileRepository(db)
    profile = profile_repo.get_or_create_profile(
        student.actor_id,
        display_name=student.actor_id,
    )
    cls_repo = ClassroomRepository(db)
    pairs = cls_repo.list_student_classrooms(student.actor_id)
    return StudentClassroomListResponse(
        student_profile=StudentProfileResponse.from_domain(profile),
        items=[
            StudentClassroomSummaryResponse(
                classroom_id=cls.classroom_id,
                name=cls.name,
                subject=cls.subject,
                grade_level=cls.grade_level,
                description=cls.description,
                teacher_name=cls.teacher_name,
                status=cls.status,
                enrolled_at=mem.enrolled_at,
                membership_status=mem.status,
            )
            for cls, mem in pairs
        ],
        total=len(pairs),
    )


@router.get(
    "/students/me/classrooms/{classroom_id}",
    response_model=StudentClassroomSummaryResponse,
    summary="Get Enrolled Classroom Details (Student)",
)
def get_my_classroom_details(
    classroom_id: str,
    student: ActorContext = Depends(require_student),
    db: DatabaseManager = Depends(get_db_manager),
) -> StudentClassroomSummaryResponse:
    """Retrieve classroom details only if the authenticated student is enrolled."""
    cls_repo = ClassroomRepository(db)
    pairs = cls_repo.list_student_classrooms(student.actor_id)
    for cls, mem in pairs:
        if cls.classroom_id == classroom_id:
            return StudentClassroomSummaryResponse(
                classroom_id=cls.classroom_id,
                name=cls.name,
                subject=cls.subject,
                grade_level=cls.grade_level,
                description=cls.description,
                teacher_name=cls.teacher_name,
                status=cls.status,
                enrolled_at=mem.enrolled_at,
                membership_status=mem.status,
            )
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You are not enrolled in this classroom.",
    )


# ---------------------------------------------------------------------------
# Student In-App Notifications
# ---------------------------------------------------------------------------


@router.get(
    "/students/me/notifications",
    response_model=StudentNotificationListResponse,
    summary="List My Assignment Notifications (Student)",
)
def list_my_notifications(
    unread_only: bool = False,
    student: ActorContext = Depends(require_student),
    db: DatabaseManager = Depends(get_db_manager),
) -> StudentNotificationListResponse:
    """Return in-app assignment notifications belonging exclusively to the authenticated student."""
    repo = NotificationRepository(db)
    items = repo.list_for_student(student.actor_id, unread_only=unread_only)
    unread_count = sum(1 for n in items if not n.is_read)
    return StudentNotificationListResponse(
        items=[StudentNotificationResponse.from_domain(n) for n in items],
        total=len(items),
        unread_count=unread_count,
    )


@router.post(
    "/students/me/notifications/{notification_id}/read",
    response_model=StudentNotificationResponse,
    summary="Mark Notification as Read (Student)",
)
def mark_my_notification_read(
    notification_id: str,
    student: ActorContext = Depends(require_student),
    db: DatabaseManager = Depends(get_db_manager),
) -> StudentNotificationResponse:
    """Mark one of the authenticated student's own notifications as read."""
    repo = NotificationRepository(db)
    updated = repo.mark_as_read(notification_id, student_actor_id=student.actor_id)
    return StudentNotificationResponse.from_domain(updated)
