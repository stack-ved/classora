"""SQLite repositories for permanent student profiles, classrooms, and enrollments.

Security & Integrity Guarantees:
- Student human-readable IDs (`NYM-<YEAR>-<6-digit>`) are generated exclusively on the
  backend inside a serialized `BEGIN IMMEDIATE` transaction and protected by `UNIQUE`
  constraints on both `actor_id` and `student_code`.
- Classroom invitation codes use `secrets.choice` from an unambiguous uppercase
  alphanumeric alphabet (never sequential DB IDs) and are protected by `UNIQUE`.
- All queries use strictly parameterized SQL.
"""

from datetime import datetime, timezone
import secrets
from typing import Any
from uuid import uuid4

from app.domain import (
    Classroom,
    ClassroomMembership,
    ClassroomStatus,
    DomainRuleViolationError,
    EnrollmentStatus,
    StudentNotification,
    StudentProfile,
)
from app.persistence.database import (
    DBConnectionAdapter,
    DatabaseManager,
    DuplicateRecordError,
    RecordNotFoundError,
    parse_db_datetime,
    parse_optional_db_datetime,
)
from app.persistence.portfolio_repository import _write_audit_log

_INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _generate_unique_public_student_id(
    conn: DBConnectionAdapter,
    *,
    max_retries: int = 12,
) -> str:
    """Generate a cryptographically random, non-sequential Student ID like 'CLS-7K9M2Q8X'."""
    for _ in range(max_retries):
        suffix = "".join(secrets.choice(_INVITE_ALPHABET) for _ in range(8))
        candidate = f"CLS-{suffix}"
        exists = conn.execute(
            "SELECT 1 FROM student_profiles WHERE public_student_id = ?",
            (candidate,),
        ).fetchone()
        if exists is None:
            return candidate
    raise DomainRuleViolationError(
        "student_id_generation_failed",
        "Unable to allocate a unique Student ID after bounded retries.",
    )


def _generate_invitation_code() -> str:
    """Generate a cryptographically unpredictable code like 'K7M9-P4X2-R8N3'."""
    parts = [
        "".join(secrets.choice(_INVITE_ALPHABET) for _ in range(4))
        for _ in range(3)
    ]
    return "-".join(parts)


def _row_to_student_profile(row: Any) -> StudentProfile:
    keys = row.keys() if hasattr(row, "keys") else ()
    return StudentProfile(
        profile_id=row["profile_id"],
        actor_id=row["actor_id"],
        student_code=row["student_code"],
        public_student_id=row["public_student_id"] if "public_student_id" in keys else None,
        display_name=row["display_name"],
        full_name=row["full_name"] if "full_name" in keys else None,
        email=row["email"] if "email" in keys else None,
        roll_number=row["roll_number"] if "roll_number" in keys else None,
        academic_level=row["academic_level"] if "academic_level" in keys else None,
        class_name=row["class_name"] if "class_name" in keys else None,
        section=row["section"] if "section" in keys else None,
        academic_year=(
            row["academic_year"] if "academic_year" in keys and row["academic_year"] else "2026-2027"
        ),
        institution=(
            row["institution"] if "institution" in keys and row["institution"] else "Classora Academy"
        ),
        admission_number=row["admission_number"] if "admission_number" in keys else None,
        photo_url=row["photo_url"] if "photo_url" in keys else None,
        photo_storage_ref=row["photo_storage_ref"] if "photo_storage_ref" in keys else None,
        guardian_verification_status=(
            row["guardian_verification_status"]
            if "guardian_verification_status" in keys
            else None
        ),
        created_at=parse_db_datetime(row["created_at"]),
        updated_at=parse_optional_db_datetime(row["updated_at"]) if "updated_at" in keys else None,
    )


def _row_to_classroom(row: Any) -> Classroom:
    return Classroom(
        classroom_id=row["classroom_id"],
        teacher_id=row["teacher_id"],
        teacher_name=row["teacher_name"],
        name=row["name"],
        subject=row["subject"],
        grade_level=row["grade_level"],
        description=row["description"],
        invitation_code=row["invitation_code"],
        status=ClassroomStatus(row["status"]),
        created_at=parse_db_datetime(row["created_at"]),
        updated_at=parse_db_datetime(row["updated_at"]),
    )


def _row_to_membership(row: Any) -> ClassroomMembership:
    keys = row.keys() if hasattr(row, "keys") else ()
    return ClassroomMembership(
        membership_id=row["membership_id"],
        classroom_id=row["classroom_id"],
        student_profile_id=row["student_profile_id"],
        student_actor_id=row["student_actor_id"],
        student_code=row["student_code"],
        student_name=row["student_name"],
        roll_number=row["roll_number"] if "roll_number" in keys else None,
        class_name=row["class_name"] if "class_name" in keys else None,
        section=row["section"] if "section" in keys else None,
        academic_year=row["academic_year"] if "academic_year" in keys else None,
        status=EnrollmentStatus(row["status"]),
        enrolled_at=parse_db_datetime(row["enrolled_at"]),
    )


def _get_or_create_student_profile_in_conn(
    conn: DBConnectionAdapter,
    actor_id: str,
    *,
    display_name: str | None = None,
    email: str | None = None,
    photo_url: str | None = None,
    initial_guardian_status: str | None = None,
    now: datetime | None = None,
) -> StudentProfile:
    existing = conn.execute(
        "SELECT * FROM student_profiles WHERE actor_id = ?",
        (actor_id,),
    ).fetchone()
    if existing is not None:
        # Lazily assign public_student_id once for legacy rows; never regenerate!
        keys = existing.keys() if hasattr(existing, "keys") else ()
        if "public_student_id" in keys and not existing["public_student_id"]:
            new_pub_id = _generate_unique_public_student_id(conn)
            conn.execute(
                "UPDATE student_profiles SET public_student_id = ? WHERE profile_id = ?",
                (new_pub_id, existing["profile_id"]),
            )
            existing = conn.execute(
                "SELECT * FROM student_profiles WHERE profile_id = ?",
                (existing["profile_id"],),
            ).fetchone()
        return _row_to_student_profile(existing)

    ts = now or datetime.now(timezone.utc)
    if conn.is_postgres:
        # Lock-free, collision-free PostgreSQL identity sequence under MVCC concurrency
        seq_row = conn.execute(
            "SELECT nextval(pg_get_serial_sequence('public.student_profiles', 'seq_num')) AS next_seq"
        ).fetchone()
        next_seq = int(seq_row["next_seq"])
    else:
        max_row = conn.execute(
            "SELECT COALESCE(MAX(seq_num), 0) AS max_seq FROM student_profiles"
        ).fetchone()
        next_seq = int(max_row["max_seq"]) + 1

    student_code = f"NYM-{ts.year}-{next_seq:06d}"
    public_student_id = _generate_unique_public_student_id(conn)
    profile_id = f"stu_{uuid4().hex[:12]}"
    clean_name = (display_name or actor_id).strip()[:120] or actor_id

    profile = StudentProfile(
        profile_id=profile_id,
        actor_id=actor_id,
        student_code=student_code,
        public_student_id=public_student_id,
        display_name=clean_name,
        email=email.strip().lower() if email else None,
        photo_url=photo_url.strip() if photo_url else None,
        guardian_verification_status=initial_guardian_status,
        created_at=ts,
    )
    if conn.is_postgres:
        conn.execute(
            """
            INSERT INTO student_profiles (
                seq_num, profile_id, actor_id, student_code, public_student_id,
                display_name, email, photo_url, guardian_verification_status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                next_seq,
                profile.profile_id,
                profile.actor_id,
                profile.student_code,
                profile.public_student_id,
                profile.display_name,
                profile.email,
                profile.photo_url,
                profile.guardian_verification_status,
                profile.created_at.isoformat(),
            ),
        )
    else:
        conn.execute(
            """
            INSERT INTO student_profiles (
                profile_id, actor_id, student_code, public_student_id,
                display_name, email, photo_url, guardian_verification_status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                profile.profile_id,
                profile.actor_id,
                profile.student_code,
                profile.public_student_id,
                profile.display_name,
                profile.email,
                profile.photo_url,
                profile.guardian_verification_status,
                profile.created_at.isoformat(),
            ),
        )
    return profile


class StudentProfileRepository:
    """Repository for permanent student identity records."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def get_or_create_profile(
        self,
        actor_id: str,
        *,
        display_name: str | None = None,
        now: datetime | None = None,
    ) -> StudentProfile:
        """Return existing permanent StudentProfile or atomically assign a new unique ID."""
        with self._db.transaction() as conn:
            return _get_or_create_student_profile_in_conn(
                conn,
                actor_id,
                display_name=display_name,
                now=now,
            )

    def get_by_actor_id(self, actor_id: str) -> StudentProfile | None:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT * FROM student_profiles WHERE actor_id = ?",
                (actor_id,),
            ).fetchone()
        return _row_to_student_profile(row) if row is not None else None

    def get_by_student_code(self, student_code: str) -> StudentProfile | None:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT * FROM student_profiles WHERE student_code = ?",
                (student_code.strip().upper(),),
            ).fetchone()
        return _row_to_student_profile(row) if row is not None else None

    def get_by_profile_id(self, profile_id: str) -> StudentProfile | None:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT * FROM student_profiles WHERE profile_id = ?",
                (profile_id,),
            ).fetchone()
        return _row_to_student_profile(row) if row is not None else None

    def get_by_public_or_code(self, identifier: str) -> StudentProfile | None:
        """Exact case-insensitive lookup by random public_student_id (CLS-...) or legacy student_code.

        Intentionally forbids wildcard/prefix search to prevent Student ID enumeration.
        """
        cleaned = (identifier or "").strip().upper()
        if not cleaned:
            return None
        with self._db.read_connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM student_profiles
                WHERE UPPER(COALESCE(public_student_id, '')) = ?
                   OR UPPER(student_code) = ?
                """,
                (cleaned, cleaned),
            ).fetchone()
        return _row_to_student_profile(row) if row is not None else None

    def ensure_google_student_onboarding_gate(
        self,
        actor_id: str,
        *,
        email: str | None = None,
        display_name: str | None = None,
        photo_url: str | None = None,
        now: datetime | None = None,
    ) -> StudentProfile:
        """Ensure a newly provisioned student (including Google OAuth) starts in
        `pending_guardian_verification` with a permanent random `public_student_id`.

        Idempotent: never creates duplicate profiles and NEVER resets an already-verified student.
        """
        ts = now or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            existing = conn.execute(
                "SELECT * FROM student_profiles WHERE actor_id = ?",
                (actor_id,),
            ).fetchone()
            if existing is None:
                return _get_or_create_student_profile_in_conn(
                    conn,
                    actor_id,
                    display_name=display_name or actor_id,
                    email=email,
                    photo_url=photo_url,
                    initial_guardian_status="pending_guardian_verification",
                    now=ts,
                )
            profile = _get_or_create_student_profile_in_conn(
                conn, actor_id, display_name=display_name, now=ts
            )
            # Sync authenticated email/photo if missing; set pending ONLY if status was never set
            updates: list[str] = []
            params: list[Any] = []
            if email and not profile.email:
                updates.append("email = ?")
                params.append(email.strip().lower())
            if photo_url and not profile.photo_url:
                updates.append("photo_url = ?")
                params.append(photo_url.strip()[:500])
            if profile.guardian_verification_status is None:
                updates.append("guardian_verification_status = ?")
                params.append("pending_guardian_verification")
            if updates:
                updates.append("updated_at = ?")
                params.append(ts.isoformat())
                params.append(profile.profile_id)
                conn.execute(
                    f"UPDATE student_profiles SET {', '.join(updates)} WHERE profile_id = ?",
                    tuple(params),
                )
                row = conn.execute(
                    "SELECT * FROM student_profiles WHERE profile_id = ?",
                    (profile.profile_id,),
                ).fetchone()
                assert row is not None
                return _row_to_student_profile(row)
            return profile

    def update_photo_storage_ref(
        self,
        actor_id: str,
        *,
        storage_ref: str,
        now: datetime | None = None,
    ) -> StudentProfile:
        ts = now or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            profile = _get_or_create_student_profile_in_conn(conn, actor_id, now=ts)
            conn.execute(
                """
                UPDATE student_profiles
                SET photo_storage_ref = ?, updated_at = ?
                WHERE profile_id = ?
                """,
                (storage_ref, ts.isoformat(), profile.profile_id),
            )
            row = conn.execute(
                "SELECT * FROM student_profiles WHERE profile_id = ?",
                (profile.profile_id,),
            ).fetchone()
            assert row is not None
            return _row_to_student_profile(row)

    def update_identity(
        self,
        actor_id: str,
        *,
        full_name: str,
        roll_number: str,
        class_name: str,
        academic_year: str = "2026-2027",
        academic_level: str | None = None,
        section: str | None = None,
        institution: str = "Classora Academy",
        admission_number: str | None = None,
        authenticated_email: str | None = None,
        photo_url: str | None = None,
        now: datetime | None = None,
    ) -> StudentProfile:
        """Create or update verified student identity, enforcing unique roll numbers per class/section/year.

        Never allows modifying `public_student_id`, `student_code`, or `guardian_verification_status`.
        """
        ts = now or datetime.now(timezone.utc)
        clean_full = full_name.strip()
        clean_roll = roll_number.strip()
        clean_class = class_name.strip()
        clean_level = (academic_level or "").strip() or None
        clean_section = (section or "").strip() or None
        clean_year = academic_year.strip() or "2026-2027"
        clean_inst = institution.strip() or "Classora Academy"
        clean_adm = (admission_number or "").strip() or None
        clean_photo = (photo_url or "").strip()[:500] or None

        if not clean_full:
            raise DomainRuleViolationError("full_name_required", "Full name is required.")
        if not clean_roll:
            raise DomainRuleViolationError("roll_number_required", "Student roll number is required.")
        if not clean_class:
            raise DomainRuleViolationError("class_name_required", "Class is required.")

        with self._db.transaction() as conn:
            profile = _get_or_create_student_profile_in_conn(
                conn,
                actor_id,
                display_name=clean_full,
                email=authenticated_email,
                now=ts,
            )
            # Enforce unique roll number within (institution, academic_year, class_name, section)
            dup = conn.execute(
                """
                SELECT profile_id FROM student_profiles
                WHERE LOWER(institution) = LOWER(?)
                  AND academic_year = ?
                  AND LOWER(COALESCE(class_name, '')) = LOWER(?)
                  AND LOWER(COALESCE(section, '')) = LOWER(?)
                  AND LOWER(COALESCE(roll_number, '')) = LOWER(?)
                  AND profile_id != ?
                """,
                (
                    clean_inst,
                    clean_year,
                    clean_class,
                    clean_section or "",
                    clean_roll,
                    profile.profile_id,
                ),
            ).fetchone()
            if dup is not None:
                raise DuplicateRecordError(
                    f"Roll number '{clean_roll}' is already registered in "
                    f"{clean_class}{f' ({clean_section})' if clean_section else ''} for {clean_year}."
                )

            conn.execute(
                """
                UPDATE student_profiles
                SET display_name = ?,
                    full_name = ?,
                    email = COALESCE(?, email),
                    roll_number = ?,
                    academic_level = COALESCE(?, academic_level),
                    class_name = ?,
                    section = ?,
                    academic_year = ?,
                    institution = ?,
                    admission_number = ?,
                    photo_url = COALESCE(?, photo_url),
                    updated_at = ?
                WHERE profile_id = ?
                """,
                (
                    clean_full,
                    clean_full,
                    authenticated_email.strip().lower() if authenticated_email else None,
                    clean_roll,
                    clean_level,
                    clean_class,
                    clean_section,
                    clean_year,
                    clean_inst,
                    clean_adm,
                    clean_photo,
                    ts.isoformat(),
                    profile.profile_id,
                ),
            )
            row = conn.execute(
                "SELECT * FROM student_profiles WHERE profile_id = ?",
                (profile.profile_id,),
            ).fetchone()
            assert row is not None
            return _row_to_student_profile(row)


class ClassroomRepository:
    """Repository for teacher classrooms, invitation codes, and student enrollments."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def create_classroom(
        self,
        *,
        teacher_id: str,
        teacher_name: str,
        name: str,
        subject: str,
        grade_level: str,
        description: str = "",
        now: datetime | None = None,
    ) -> Classroom:
        """Create a new active classroom with a unique unpredictable invitation code."""
        ts = now or datetime.now(timezone.utc)
        classroom_id = f"cls_{uuid4().hex[:12]}"

        with self._db.transaction() as conn:
            invite_code = self._allocate_unique_code(conn)
            classroom = Classroom(
                classroom_id=classroom_id,
                teacher_id=teacher_id,
                teacher_name=teacher_name,
                name=name,
                subject=subject,
                grade_level=grade_level,
                description=description,
                invitation_code=invite_code,
                status=ClassroomStatus.ACTIVE,
                created_at=ts,
                updated_at=ts,
            )
            conn.execute(
                """
                INSERT INTO classrooms (
                    classroom_id, teacher_id, teacher_name, name, subject,
                    grade_level, description, invitation_code, status,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    classroom.classroom_id,
                    classroom.teacher_id,
                    classroom.teacher_name,
                    classroom.name,
                    classroom.subject,
                    classroom.grade_level,
                    classroom.description,
                    classroom.invitation_code,
                    classroom.status.value,
                    classroom.created_at.isoformat(),
                    classroom.updated_at.isoformat(),
                ),
            )
        return classroom

    @staticmethod
    def _allocate_unique_code(conn: DBConnectionAdapter) -> str:
        for _ in range(10):
            candidate = _generate_invitation_code()
            exists = conn.execute(
                "SELECT 1 FROM classrooms WHERE invitation_code = ?",
                (candidate,),
            ).fetchone()
            if exists is None:
                return candidate
        raise RuntimeError("Failed to allocate unique classroom invitation code.")

    def get_by_id(self, classroom_id: str) -> Classroom | None:
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT * FROM classrooms WHERE classroom_id = ?",
                (classroom_id,),
            ).fetchone()
        return _row_to_classroom(row) if row is not None else None

    def get_by_invitation_code(self, invitation_code: str) -> Classroom | None:
        normalized = invitation_code.strip().upper()
        with self._db.read_connection() as conn:
            row = conn.execute(
                "SELECT * FROM classrooms WHERE invitation_code = ?",
                (normalized,),
            ).fetchone()
        return _row_to_classroom(row) if row is not None else None

    def list_by_teacher(self, teacher_id: str) -> list[tuple[Classroom, int]]:
        """List a teacher's classrooms alongside active enrolled student counts."""
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT c.*, COUNT(m.membership_id) AS member_count
                FROM classrooms c
                LEFT JOIN classroom_memberships m
                    ON m.classroom_id = c.classroom_id AND m.status = 'active'
                WHERE c.teacher_id = ?
                GROUP BY c.classroom_id
                ORDER BY c.created_at DESC, c.classroom_id ASC
                """,
                (teacher_id,),
            ).fetchall()
        return [(_row_to_classroom(r), int(r["member_count"])) for r in rows]

    def update_classroom(
        self,
        classroom_id: str,
        *,
        teacher_id: str,
        name: str | None = None,
        subject: str | None = None,
        grade_level: str | None = None,
        description: str | None = None,
        updated_at: datetime | None = None,
    ) -> Classroom:
        """Update classroom metadata (enforcing teacher ownership)."""
        ts = updated_at or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM classrooms WHERE classroom_id = ?",
                (classroom_id,),
            ).fetchone()
            if row is None:
                raise RecordNotFoundError(f"Classroom '{classroom_id}' not found.")
            existing = _row_to_classroom(row)
            if existing.teacher_id != teacher_id:
                raise DomainRuleViolationError(
                    "classroom_owner_mismatch",
                    "Only the owning teacher may modify this classroom.",
                )
            updated = Classroom.model_validate(
                existing.model_copy(
                    update={
                        "name": name if name is not None else existing.name,
                        "subject": subject if subject is not None else existing.subject,
                        "grade_level": (
                            grade_level if grade_level is not None else existing.grade_level
                        ),
                        "description": (
                            description if description is not None else existing.description
                        ),
                        "updated_at": ts,
                    }
                ).model_dump()
            )
            conn.execute(
                """
                UPDATE classrooms
                SET name = ?, subject = ?, grade_level = ?, description = ?, updated_at = ?
                WHERE classroom_id = ?
                """,
                (
                    updated.name,
                    updated.subject,
                    updated.grade_level,
                    updated.description,
                    updated.updated_at.isoformat(),
                    classroom_id,
                ),
            )
        return updated

    def set_status(
        self,
        classroom_id: str,
        *,
        teacher_id: str,
        status: ClassroomStatus,
        updated_at: datetime | None = None,
    ) -> Classroom:
        """Activate or deactivate a classroom (enforcing teacher ownership)."""
        ts = updated_at or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM classrooms WHERE classroom_id = ?",
                (classroom_id,),
            ).fetchone()
            if row is None:
                raise RecordNotFoundError(f"Classroom '{classroom_id}' not found.")
            existing = _row_to_classroom(row)
            if existing.teacher_id != teacher_id:
                raise DomainRuleViolationError(
                    "classroom_owner_mismatch",
                    "Only the owning teacher may change classroom status.",
                )
            updated = Classroom.model_validate(
                existing.model_copy(
                    update={"status": status, "updated_at": ts}
                ).model_dump()
            )
            conn.execute(
                "UPDATE classrooms SET status = ?, updated_at = ? WHERE classroom_id = ?",
                (updated.status.value, updated.updated_at.isoformat(), classroom_id),
            )
        return updated

    def regenerate_invitation_code(
        self,
        classroom_id: str,
        *,
        teacher_id: str,
        updated_at: datetime | None = None,
    ) -> Classroom:
        """Replace a classroom's invitation code with a fresh unpredictable code."""
        ts = updated_at or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM classrooms WHERE classroom_id = ?",
                (classroom_id,),
            ).fetchone()
            if row is None:
                raise RecordNotFoundError(f"Classroom '{classroom_id}' not found.")
            existing = _row_to_classroom(row)
            if existing.teacher_id != teacher_id:
                raise DomainRuleViolationError(
                    "classroom_owner_mismatch",
                    "Only the owning teacher may regenerate the invitation code.",
                )
            new_code = self._allocate_unique_code(conn)
            updated = Classroom.model_validate(
                existing.model_copy(
                    update={"invitation_code": new_code, "updated_at": ts}
                ).model_dump()
            )
            conn.execute(
                "UPDATE classrooms SET invitation_code = ?, updated_at = ? WHERE classroom_id = ?",
                (
                    updated.invitation_code,
                    updated.updated_at.isoformat(),
                    classroom_id,
                ),
            )
        return updated

    def enroll_student(
        self,
        invitation_code: str,
        *,
        student_actor_id: str,
        student_display_name: str | None = None,
        enrolled_at: datetime | None = None,
    ) -> tuple[Classroom, StudentProfile, ClassroomMembership]:
        """Atomically validate invitation, ensure permanent student ID, and enroll student."""
        ts = enrolled_at or datetime.now(timezone.utc)
        normalized_code = invitation_code.strip().upper()

        with self._db.transaction() as conn:
            cls_row = conn.execute(
                "SELECT * FROM classrooms WHERE invitation_code = ?",
                (normalized_code,),
            ).fetchone()
            if cls_row is None:
                raise RecordNotFoundError("Classroom invitation code is invalid.")
            classroom = _row_to_classroom(cls_row)
            if classroom.status != ClassroomStatus.ACTIVE:
                raise DomainRuleViolationError(
                    "classroom_inactive",
                    "This classroom is currently inactive and not accepting new enrollments.",
                )

            profile = _get_or_create_student_profile_in_conn(
                conn,
                student_actor_id,
                display_name=student_display_name,
                now=ts,
            )

            existing_mem = conn.execute(
                """
                SELECT 1 FROM classroom_memberships
                WHERE classroom_id = ? AND student_profile_id = ?
                """,
                (classroom.classroom_id, profile.profile_id),
            ).fetchone()
            if existing_mem is not None:
                raise DomainRuleViolationError(
                    "already_enrolled",
                    "You are already enrolled in this classroom.",
                )

            membership = ClassroomMembership(
                membership_id=f"mem_{uuid4().hex[:12]}",
                classroom_id=classroom.classroom_id,
                student_profile_id=profile.profile_id,
                student_actor_id=profile.actor_id,
                student_code=profile.student_code,
                student_name=profile.display_name,
                status=EnrollmentStatus.ACTIVE,
                enrolled_at=ts,
            )
            conn.execute(
                """
                INSERT INTO classroom_memberships (
                    membership_id, classroom_id, student_profile_id, status, enrolled_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    membership.membership_id,
                    membership.classroom_id,
                    membership.student_profile_id,
                    membership.status.value,
                    membership.enrolled_at.isoformat(),
                ),
            )
        return classroom, profile, membership

    def enroll_student_by_teacher(
        self,
        classroom_id: str,
        *,
        teacher_id: str,
        student_identifier: str,
        enrolled_at: datetime | None = None,
    ) -> tuple[Classroom, StudentProfile, ClassroomMembership]:
        """Authorized owning teacher enrolls a guardian-verified, profile-complete student by Student ID."""
        ts = enrolled_at or datetime.now(timezone.utc)
        cleaned_id = (student_identifier or "").strip().upper()
        if not cleaned_id:
            raise DomainRuleViolationError("student_id_required", "Student ID is required.")

        with self._db.transaction() as conn:
            cls_row = conn.execute(
                "SELECT * FROM classrooms WHERE classroom_id = ?",
                (classroom_id,),
            ).fetchone()
            if cls_row is None:
                raise RecordNotFoundError(f"Classroom '{classroom_id}' not found.")
            classroom = _row_to_classroom(cls_row)
            if classroom.teacher_id != teacher_id:
                raise DomainRuleViolationError(
                    "classroom_owner_mismatch",
                    "Only the owning teacher may enroll students into this classroom.",
                )
            if classroom.status != ClassroomStatus.ACTIVE:
                raise DomainRuleViolationError(
                    "classroom_inactive",
                    "This classroom is inactive and cannot accept new enrollments.",
                )

            sp_row = conn.execute(
                """
                SELECT * FROM student_profiles
                WHERE UPPER(COALESCE(public_student_id, '')) = ?
                   OR UPPER(student_code) = ?
                """,
                (cleaned_id, cleaned_id),
            ).fetchone()
            if sp_row is None:
                raise RecordNotFoundError(f"No student found with Student ID '{cleaned_id}'.")
            profile = _row_to_student_profile(sp_row)

            # Enforce mandatory guardian verification before teacher enrollment
            if profile.guardian_verification_status != "guardian_verified":
                raise DomainRuleViolationError(
                    "student_guardian_unverified",
                    "Cannot enroll student until their guardian email is verified.",
                )
            # Enforce completed student profile before teacher enrollment
            if not profile.is_identity_complete:
                raise DomainRuleViolationError(
                    "student_profile_incomplete",
                    "Cannot enroll student until they complete their profile "
                    f"(missing: {', '.join(profile.missing_identity_fields)}).",
                )

            existing_mem = conn.execute(
                """
                SELECT 1 FROM classroom_memberships
                WHERE classroom_id = ? AND student_profile_id = ?
                """,
                (classroom.classroom_id, profile.profile_id),
            ).fetchone()
            if existing_mem is not None:
                raise DomainRuleViolationError(
                    "already_enrolled",
                    "This student is already enrolled in this classroom.",
                )

            membership = ClassroomMembership(
                membership_id=f"mem_{uuid4().hex[:12]}",
                classroom_id=classroom.classroom_id,
                student_profile_id=profile.profile_id,
                student_actor_id=profile.actor_id,
                student_code=profile.student_code,
                student_name=profile.full_name or profile.display_name,
                roll_number=profile.roll_number,
                class_name=profile.class_name,
                section=profile.section,
                academic_year=profile.academic_year,
                status=EnrollmentStatus.ACTIVE,
                enrolled_at=ts,
            )
            conn.execute(
                """
                INSERT INTO classroom_memberships (
                    membership_id, classroom_id, student_profile_id,
                    status, enrolled_by_teacher_id, enrolled_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    membership.membership_id,
                    membership.classroom_id,
                    membership.student_profile_id,
                    membership.status.value,
                    teacher_id,
                    membership.enrolled_at.isoformat(),
                ),
            )
            _write_audit_log(
                conn,
                entity_type="classroom_membership",
                entity_id=membership.membership_id,
                student_profile_id=profile.profile_id,
                actor_id=teacher_id,
                action="teacher_enrolled_student",
                new_value={
                    "classroom_id": classroom.classroom_id,
                    "public_student_id": profile.public_student_id,
                },
                now=ts,
            )
        return classroom, profile, membership

    def list_members(
        self,
        classroom_id: str,
        *,
        search: str | None = None,
    ) -> list[ClassroomMembership]:
        """List enrolled students in a classroom with optional name/ID search."""
        base_sql = """
            SELECT
                m.membership_id,
                m.classroom_id,
                m.student_profile_id,
                p.actor_id AS student_actor_id,
                p.student_code AS student_code,
                COALESCE(p.full_name, p.display_name) AS student_name,
                p.roll_number AS roll_number,
                p.class_name AS class_name,
                p.section AS section,
                p.academic_year AS academic_year,
                m.status,
                m.enrolled_at
            FROM classroom_memberships m
            JOIN student_profiles p ON p.profile_id = m.student_profile_id
            WHERE m.classroom_id = ?
        """
        params: list[object] = [classroom_id]
        if search and search.strip():
            pattern = f"%{search.strip()}%"
            base_sql += (
                " AND (LOWER(COALESCE(p.full_name, p.display_name)) LIKE LOWER(?) "
                "OR LOWER(p.student_code) LIKE LOWER(?) "
                "OR LOWER(COALESCE(p.roll_number, '')) LIKE LOWER(?))"
            )
            params.extend([pattern, pattern, pattern])
        base_sql += " ORDER BY m.enrolled_at ASC, p.student_code ASC"

        with self._db.read_connection() as conn:
            rows = conn.execute(base_sql, tuple(params)).fetchall()
        return [_row_to_membership(r) for r in rows]

    def list_student_classrooms(
        self,
        student_actor_id: str,
    ) -> list[tuple[Classroom, ClassroomMembership]]:
        """Return only classrooms in which `student_actor_id` is enrolled."""
        with self._db.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT
                    c.*,
                    m.membership_id,
                    m.student_profile_id,
                    p.actor_id AS student_actor_id,
                    p.student_code AS student_code,
                    p.display_name AS student_name,
                    m.status AS membership_status,
                    m.enrolled_at
                FROM classroom_memberships m
                JOIN student_profiles p ON p.profile_id = m.student_profile_id
                JOIN classrooms c ON c.classroom_id = m.classroom_id
                WHERE p.actor_id = ? AND m.status = 'active'
                ORDER BY m.enrolled_at DESC, c.name ASC
                """,
                (student_actor_id,),
            ).fetchall()

        results: list[tuple[Classroom, ClassroomMembership]] = []
        for r in rows:
            classroom = _row_to_classroom(r)
            membership = ClassroomMembership(
                membership_id=r["membership_id"],
                classroom_id=r["classroom_id"],
                student_profile_id=r["student_profile_id"],
                student_actor_id=r["student_actor_id"],
                student_code=r["student_code"],
                student_name=r["student_name"],
                status=EnrollmentStatus(r["membership_status"]),
                enrolled_at=parse_db_datetime(r["enrolled_at"]),
            )
            results.append((classroom, membership))
        return results


def _row_to_notification(row: Any) -> StudentNotification:
    return StudentNotification(
        notification_id=row["notification_id"],
        student_actor_id=row["student_actor_id"],
        classroom_id=row["classroom_id"],
        classroom_name=row["classroom_name"],
        assignment_id=row["assignment_id"],
        assignment_title=row["assignment_title"],
        due_at=parse_optional_db_datetime(row["due_at"]),
        link_path=row["link_path"],
        message=row["message"],
        is_read=bool(row["is_read"]),
        created_at=parse_db_datetime(row["created_at"]),
        read_at=parse_optional_db_datetime(row["read_at"]),
    )


class NotificationRepository:
    """Repository for student in-app assignment notifications."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def list_for_student(
        self,
        student_actor_id: str,
        *,
        unread_only: bool = False,
    ) -> list[StudentNotification]:
        with self._db.read_connection() as conn:
            sql = "SELECT * FROM student_notifications WHERE student_actor_id = ?"
            params: list[object] = [student_actor_id]
            if unread_only:
                sql += " AND is_read = ?"
                params.append(conn.bool_param(False))
            sql += " ORDER BY created_at DESC, notification_id ASC"
            rows = conn.execute(sql, tuple(params)).fetchall()
        return [_row_to_notification(r) for r in rows]

    def mark_as_read(
        self,
        notification_id: str,
        *,
        student_actor_id: str,
        read_at: datetime | None = None,
    ) -> StudentNotification:
        ts = read_at or datetime.now(timezone.utc)
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM student_notifications WHERE notification_id = ?",
                (notification_id,),
            ).fetchone()
            if row is None:
                raise RecordNotFoundError(f"Notification '{notification_id}' not found.")
            existing = _row_to_notification(row)
            if existing.student_actor_id != student_actor_id:
                raise DomainRuleViolationError(
                    "notification_owner_mismatch",
                    "Not authorized to access or update another student's notification.",
                )
            if existing.is_read:
                return existing
            updated = StudentNotification.model_validate(
                existing.model_copy(update={"is_read": True, "read_at": ts}).model_dump()
            )
            conn.execute(
                """
                UPDATE student_notifications
                SET is_read = ?, read_at = ?
                WHERE notification_id = ?
                """,
                (conn.bool_param(True), ts.isoformat(), notification_id),
            )
        return updated
