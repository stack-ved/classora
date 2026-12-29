"""Phase 7: Class Performance Analysis strictly grounded in Teacher-Approved Results.

Guarantees:
- Official class statistics (average, highest, lowest, question success rates) use ONLY
  teacher-approved / published reviews (`review_status IN ('approved', 'published')`).
- Unapproved AI provisional marks are NEVER included in official class statistics.
- Clearly distinguishes teacher-confirmed statistics from AI-detected conceptual patterns.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from app.domain.models import DomainRuleViolationError
from app.persistence.database import DatabaseManager, RecordNotFoundError, parse_db_json


class ClassPerformanceAnalyticsService:
    """Compute teacher-confirmed class performance reports with AI misconception insights."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def generate_assignment_class_report(
        self,
        assignment_id: str,
        *,
        teacher_id: str,
    ) -> dict[str, Any]:
        with self._db.read_connection() as conn:
            a_row = conn.execute(
                "SELECT assignment_id, teacher_id, title, subject, total_max_marks FROM assignments WHERE assignment_id = ?",
                (assignment_id,),
            ).fetchone()
            if a_row is None:
                raise RecordNotFoundError(f"Assignment '{assignment_id}' not found.")
            if a_row["teacher_id"] != teacher_id:
                raise DomainRuleViolationError(
                    "assignment_owner_mismatch",
                    "Only the owning teacher may view class performance reports for this assignment.",
                )

            # Strictly select ONLY teacher-approved or published reviews
            approved_rows = conn.execute(
                """
                SELECT
                    r.job_id,
                    r.submission_id,
                    r.review_status,
                    r.final_total_marks,
                    r.max_total_marks,
                    r.teacher_question_overrides_json,
                    j.student_actor_id,
                    COALESCE(p.full_name, p.display_name, j.student_actor_id) AS student_name
                FROM ai_teacher_reviews r
                JOIN ai_evaluation_jobs j ON j.job_id = r.job_id
                LEFT JOIN student_profiles p ON p.actor_id = j.student_actor_id
                WHERE j.assignment_id = ?
                  AND r.review_status IN ('approved', 'published')
                """,
                (assignment_id,),
            ).fetchall()

            pending_ai_count = conn.execute(
                """
                SELECT COUNT(*) FROM ai_evaluation_jobs
                WHERE assignment_id = ?
                  AND status IN ('queued', 'processing', 'completed', 'needs_review', 'teacher_review')
                """,
                (assignment_id,),
            ).fetchone()[0]

            approved_job_ids = [r["job_id"] for r in approved_rows]
            q_eval_rows: list[Any] = []
            if approved_job_ids:
                placeholders = ",".join("?" for _ in approved_job_ids)
                q_eval_rows = conn.execute(
                    f"""
                    SELECT job_id, question_id, question_number, question_text,
                           status, suggested_marks, max_marks, mistake_diagnosis_json
                    FROM ai_question_evaluations
                    WHERE job_id IN ({placeholders})
                    """,
                    tuple(approved_job_ids),
                ).fetchall()

        total_approved = len(approved_rows)
        percentages: list[float] = []
        students_needing_support: list[dict[str, Any]] = []
        overrides_by_job: dict[str, dict[str, Any]] = {}

        for r in approved_rows:
            final_m = float(r["final_total_marks"] or 0.0)
            max_m = float(r["max_total_marks"] or a_row["total_max_marks"] or 0.0)
            pct = round((final_m / max_m) * 100.0, 2) if max_m > 0 else 0.0
            percentages.append(pct)
            overrides_by_job[r["job_id"]] = (
                parse_db_json(r["teacher_question_overrides_json"]) or {}
            )
            if pct < 50.0:
                students_needing_support.append(
                    {
                        "student_name": r["student_name"],
                        "submission_id": r["submission_id"],
                        "final_marks": final_m,
                        "max_marks": max_m,
                        "percentage": pct,
                    }
                )

        q_stats: dict[str, dict[str, Any]] = defaultdict(
            lambda: {
                "question_number": "",
                "question_text": "",
                "max_marks": 0.0,
                "earned_sum": 0.0,
                "attempts": 0,
            }
        )
        concept_counter: Counter[str] = Counter()
        error_counter: Counter[str] = Counter()

        for q in q_eval_rows:
            qid = q["question_id"]
            st = q_stats[qid]
            st["question_number"] = q["question_number"]
            st["question_text"] = q["question_text"]
            st["max_marks"] = float(q["max_marks"])
            st["attempts"] += 1

            ov = overrides_by_job.get(q["job_id"], {}).get(qid)
            earned = float(ov["final_marks"]) if ov and "final_marks" in ov else float(q["suggested_marks"])
            st["earned_sum"] += earned

            diag = parse_db_json(q["mistake_diagnosis_json"])
            if isinstance(diag, dict) and earned < float(q["max_marks"]):
                concept = str(diag.get("underlying_concept") or "").strip()
                if concept:
                    concept_counter[concept] += 1
                what_wrong = str(diag.get("what_is_wrong") or "").strip()
                if what_wrong:
                    error_counter[what_wrong[:140]] += 1

        question_success_rates = []
        for qid, st in sorted(q_stats.items(), key=lambda item: item[1]["question_number"]):
            denom = st["max_marks"] * st["attempts"]
            rate = round((st["earned_sum"] / denom) * 100.0, 2) if denom > 0 else 0.0
            question_success_rates.append(
                {
                    "question_id": qid,
                    "question_number": st["question_number"],
                    "question_text": st["question_text"],
                    "attempts": st["attempts"],
                    "average_score_pct": rate,
                }
            )

        misunderstood = [
            {"concept": c, "occurrences": n} for c, n in concept_counter.most_common(6)
        ]
        common_errors = [
            {"error": e, "occurrences": n} for e, n in error_counter.most_common(6)
        ]
        reteaching = [m["concept"] for m in misunderstood if m["occurrences"] >= 1][:5]

        return {
            "assignment_id": assignment_id,
            "assignment_title": a_row["title"],
            "subject": a_row["subject"],
            "data_source_notice": (
                "Official class performance statistics are calculated strictly from teacher-approved "
                "and published evaluations. Unapproved AI drafts are excluded."
            ),
            "teacher_confirmed_statistics": {
                "approved_submission_count": total_approved,
                "pending_unapproved_ai_count": int(pending_ai_count),
                "class_average_pct": round(sum(percentages) / total_approved, 2)
                if total_approved > 0
                else None,
                "highest_pct": max(percentages) if percentages else None,
                "lowest_pct": min(percentages) if percentages else None,
                "question_success_rates": question_success_rates,
                "students_needing_support": students_needing_support,
            },
            "ai_assisted_insights": {
                "most_misunderstood_concepts": misunderstood,
                "common_calculation_errors": common_errors,
                "concepts_requiring_reteaching": reteaching,
            },
        }
