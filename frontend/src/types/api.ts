/**
 * TypeScript contracts mirroring the verified FastAPI backend schemas (Phases 1–5).
 * Do not invent fields that do not exist in backend responses.
 */

export type ActorRole = 'teacher' | 'student' | 'guardian' | 'administrator';

export interface DemoActor {
  actorId: string;
  role: ActorRole;
  label: string;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
}

export interface SystemInfoResponse {
  application: string;
  version: string;
  environment: 'development' | 'testing' | 'production';
  api_prefix: string;
  debug?: boolean;
}

export interface ValidationErrorDetail {
  field: string;
  message: string;
  type: string;
}

export interface ApiErrorPayload {
  error: string;
  detail: string;
  errors?: ValidationErrorDetail[];
}

export type AssignmentStatus = 'draft' | 'open' | 'closed' | 'archived';

export type SubmissionStatus =
  | 'submitted'
  | 'processing'
  | 'ready_for_teacher_review'
  | 'needs_manual_transcription'
  | 'evaluation_unavailable'
  | 'review_in_progress'
  | 'reviewed'
  | 'released';

export type CriterionType =
  | 'initial_equation'
  | 'intermediate_step'
  | 'final_answer'
  | 'expression_match'
  | 'manual_review';

export interface RubricCriterionInput {
  criterion_id: string;
  description: string;
  marks: number;
  criterion_type: CriterionType;
  expected_math?: string | null;
  requires_teacher_review?: boolean;
}

export interface MarkingRubricInput {
  question_id: string;
  rubric_version_id?: string;
  max_marks: number;
  criteria: RubricCriterionInput[];
}

export interface AssignmentQuestionCreateRequest {
  question_id: string;
  prompt: string;
  max_marks: number;
  rubric_version_id?: string | null;
  rubric?: MarkingRubricInput | null;
}

export interface AssignmentCreateRequest {
  assignment_id?: string;
  title: string;
  description: string;
  subject?: string;
  topic?: string;
  assessment_instructions?: string;
  academic_year?: string;
  questions: AssignmentQuestionCreateRequest[];
  total_max_marks: number;
  rubric_version_id?: string | null;
  classroom_id: string;
  published_at?: string | null;
  due_at?: string | null;
  due_timezone?: string;
  allow_late_submissions?: boolean;
  allow_resubmission?: boolean;
  status: AssignmentStatus;
  source_document_ref?: string | null;
  teacher_confirmed_extraction?: boolean;
}

export type PDFQuestionExtractionStatus =
  | 'extracted'
  | 'extracted_with_warnings'
  | 'needs_manual_entry'
  | 'invalid_document';

export type DocumentBlockClassification =
  | 'QUESTION'
  | 'SUBQUESTION'
  | 'INSTRUCTION'
  | 'EXAM_RULE'
  | 'SECTION_HEADING'
  | 'DOCUMENT_METADATA'
  | 'MARKS_INFORMATION'
  | 'EXAMPLE'
  | 'DIAGRAM_OR_TABLE_CONTEXT'
  | 'PAGE_NUMBER'
  | 'FOOTNOTE'
  | 'OTHER';

export type QuestionConfidenceTier = 'high' | 'medium' | 'low';

export interface ClassifiedContentBlock {
  block_id: string;
  original_text: string;
  page_number: number;
  extraction_source: 'pdf_text' | 'ocr';
  classification: DocumentBlockClassification;
  confidence_score: number;
  confidence_tier: QuestionConfidenceTier;
  reason: string;
  question_label: string | null;
  parent_question_ref: string | null;
  associated_marks: number | null;
  mathematical_content: string[];
  requires_teacher_review: boolean;
  continuation_of_block_id: string | null;
}

export interface DocumentContextSummary {
  instructions: string[];
  exam_rules: string[];
  section_headings: string[];
  examples: string[];
  document_metadata: string[];
  marks_information: string[];
  diagrams_or_tables: string[];
  filtered_non_question_count: number;
}

export interface ExtractedAssignmentQuestion {
  question_number: number;
  detected_label: string | null;
  prompt: string;
  source_page_number: number;
  extraction_source: 'pdf_text' | 'ocr';
  suggested_marks: number | null;
  is_uncertain: boolean;
  warnings: string[];
  classification?: DocumentBlockClassification;
  confidence_score?: number;
  confidence_tier?: QuestionConfidenceTier;
  classification_reason?: string;
  mathematical_content?: string[];
  subquestions?: string[];
  continuation_pages?: number[];
  section_heading?: string | null;
  requires_teacher_review?: boolean;
}

export interface AssignmentPDFExtractionResponse {
  status: PDFQuestionExtractionStatus;
  filename: string;
  file_size_bytes: number;
  page_count: number;
  source_document_ref: string;
  questions: ExtractedAssignmentQuestion[];
  classified_blocks?: ClassifiedContentBlock[];
  document_context?: DocumentContextSummary;
  classifier_used?: 'gemini_semantic' | 'conservative_fallback';
  warnings: string[];
  used_ocr_pages: number[];
  manual_fallback_required: boolean;
  requires_teacher_confirmation: true;
  is_published: false;
  message: string;
}

export interface AssignmentQuestionResponse {
  question_id: string;
  prompt: string;
  max_marks: number;
  rubric_version_id: string | null;
  has_rubric: boolean;
}

export interface AssignmentResponse {
  assignment_id: string;
  teacher_id: string;
  title: string;
  description: string;
  questions: AssignmentQuestionResponse[];
  total_max_marks: number;
  rubric_version_id: string | null;
  classroom_id: string | null;
  created_at: string;
  published_at: string | null;
  due_at: string | null;
  due_timezone: string;
  allow_late_submissions: boolean;
  has_source_document: boolean;
  status: AssignmentStatus;
}

export interface AssignmentListResponse {
  items: AssignmentResponse[];
  total: number;
}

export interface DocumentMetadataResponse {
  filename: string;
  source_format: 'pdf' | 'png' | 'jpeg';
  mime_type: string;
  file_size_bytes: number;
  page_count: number;
  document_sha256: string | null;
}

export interface ProvisionalEvaluationResponse {
  workflow_status: string;
  provisional_awarded_marks: number | null;
  provisional_confirmed_marks: number;
  max_marks: number;
  review_reasons: string[];
  is_provisional: true;
  requires_teacher_review: true;
  is_teacher_approved: false;
  is_published: false;
}

export interface OCRCorrection {
  page_index: number;
  page_number: number;
  block_reading_order?: number | null;
  original_ocr_text: string;
  corrected_text: string;
  note?: string | null;
}

export interface QuestionMarkAdjustment {
  question_id: string;
  max_marks: number;
  provisional_marks?: number | null;
  confirmed_marks: number;
  adjustment_reason?: string | null;
}

export interface ExtractedBlockView {
  page_number: number;
  reading_order: number;
  text: string;
  block_type: string;
  confidence: number | null;
}

export interface StepReasoningView {
  step_index: number;
  from_text: string;
  to_text: string;
  status: string;
  explanation: string;
}

export interface CriterionAnalysisView {
  criterion_id: string;
  status: string;
  awarded_marks: number | null;
  max_marks: number;
  student_text: string | null;
  expected_math: string | null;
  explanation: string;
  requires_human_review: boolean;
}

export interface PersonalizedFeedbackDraft {
  strengths: string[];
  misconceptions: string[];
  incorrect_steps: string[];
  suggested_corrections: string[];
  recommended_practice_topics: string[];
}

export interface SuspectedMisconception {
  misconception_code: string;
  label: string;
  evidence_status: 'suspected' | 'confirmed_step_error';
  cited_evidence: string[];
  explanation: string;
  teaching_intervention: string;
  follow_up_activity: string;
}

export interface PedagogicalFeedbackPlan {
  what_understood_correctly: string[];
  what_needs_improvement: string[];
  where_error_occurred: string | null;
  why_error_occurred: string | null;
  how_to_correct: string | null;
  next_learning_activity: string;
}

export interface ClassroomIntelligenceReport {
  question_id: string | null;
  max_marks: number | null;
  suggested_marks: number | null;
  decision_state: string;
  marking_classification: string;
  student_evidence: string[];
  correct_elements: string[];
  incorrect_elements: string[];
  missing_elements: string[];
  reasoning_assessment: string;
  follow_through_valid: boolean;
  alternative_method_detected: boolean;
  rubric_criteria_satisfied: string[];
  rubric_criteria_not_satisfied: string[];
  marks_explanation: string;
  suspected_misconceptions: SuspectedMisconception[];
  pedagogical_feedback: PedagogicalFeedbackPlan;
  uncertainty_reasons: string[];
  requires_teacher_review: boolean;
  is_provisional: true;
  prompt_version: string;
}

export interface SubmissionAnalysisEvidence {
  extracted_text: string;
  extracted_blocks: ExtractedBlockView[];
  ocr_status: string;
  ocr_warnings: string[];
  document_warnings: string[];
  step_transitions: StepReasoningView[];
  criterion_analyses: CriterionAnalysisView[];
  detected_mistakes: string[];
  uncertain_items: string[];
  feedback_draft: PersonalizedFeedbackDraft;
  classroom_intelligence?: ClassroomIntelligenceReport | null;
}

export interface TeacherReviewSubmitRequest {
  review_id?: string;
  ocr_corrections: OCRCorrection[];
  question_adjustments: QuestionMarkAdjustment[];
  confirmed_total_marks: number;
  max_marks: number;
  teacher_feedback: string;
  structured_feedback?: PersonalizedFeedbackDraft | null;
}

export interface TeacherReviewResponse {
  review_id: string;
  submission_id: string;
  teacher_id: string;
  ocr_corrections: OCRCorrection[];
  question_adjustments: QuestionMarkAdjustment[];
  confirmed_total_marks: number;
  max_marks: number;
  teacher_feedback: string;
  reviewed_at: string;
  is_approved: boolean;
  approved_at: string | null;
  is_released: boolean;
  released_at: string | null;
}

export interface SubmissionTeacherResponse {
  submission_id: string;
  assignment_id: string;
  student_id: string;
  submitted_at: string;
  updated_at: string;
  status: SubmissionStatus;
  is_late: boolean;
  document_metadata: DocumentMetadataResponse;
  provisional_evaluation: ProvisionalEvaluationResponse | null;
  active_reviewer_id: string | null;
  teacher_review: TeacherReviewResponse | null;
}

export interface SubmissionStudentResponse {
  submission_id: string;
  assignment_id: string;
  student_id: string;
  submitted_at: string;
  updated_at: string;
  status: SubmissionStatus;
  is_late: boolean;
  document_metadata: DocumentMetadataResponse;
  is_released: boolean;
}

export interface SubmissionUploadResponse {
  submission: SubmissionStudentResponse;
  warnings: string[];
  storage_limitation_note: string;
}

export interface TeacherSubmissionListResponse {
  items: SubmissionTeacherResponse[];
  total: number;
}

export interface StudentSubmissionListResponse {
  items: SubmissionStudentResponse[];
  total: number;
}

export interface TeacherReviewPackageResponse {
  assignment: AssignmentResponse;
  submission: SubmissionTeacherResponse;
  student_name?: string | null;
  student_code?: string | null;
  classroom_name?: string | null;
  analysis_evidence?: SubmissionAnalysisEvidence | null;
  structured_feedback?: PersonalizedFeedbackDraft | null;
  original_document_stored: boolean;
  storage_limitation_note: string;
}

export interface StudentQuestionScoreResponse {
  question_id: string;
  confirmed_marks: number;
  max_marks: number;
}

export interface StudentResultResponse {
  submission_id: string;
  assignment_id: string;
  student_id: string;
  confirmed_total_marks: number;
  max_marks: number;
  question_results: StudentQuestionScoreResponse[];
  teacher_feedback: string;
  reviewed_by_teacher_id: string;
  released_at: string;
  is_teacher_approved: true;
  is_released: true;
}

export interface StudentResultListResponse {
  items: StudentResultResponse[];
  total: number;
}

export interface TeacherReleaseResponse {
  submission: SubmissionTeacherResponse;
  released_result: StudentResultResponse;
}

// ---------------------------------------------------------------------------
// Classroom Management & Permanent Student Identity
// ---------------------------------------------------------------------------

export type ClassroomStatus = 'active' | 'inactive';
export type EnrollmentStatus = 'active' | 'removed';

export interface StudentProfileResponse {
  profile_id: string;
  actor_id: string;
  student_code: string;
  public_student_id?: string | null;
  display_name: string;
  full_name?: string | null;
  email?: string | null;
  roll_number?: string | null;
  academic_level?: string | null;
  class_name?: string | null;
  section?: string | null;
  academic_year?: string;
  institution?: string;
  admission_number?: string | null;
  photo_url?: string | null;
  has_uploaded_photo?: boolean;
  guardian_verification_status?: string | null;
  is_identity_complete?: boolean;
  missing_identity_fields?: string[];
  created_at: string;
  updated_at?: string | null;
}

export interface StudentIdentityUpdateRequest {
  full_name: string;
  roll_number: string;
  academic_level?: string | null;
  class_name: string;
  academic_year: string;
  section?: string | null;
  institution?: string;
  admission_number?: string | null;
  photo_url?: string | null;
}

export interface TeacherStudentPreviewResponse {
  profile_id: string;
  public_student_id: string | null;
  student_code: string;
  full_name: string;
  roll_number: string | null;
  institution: string;
  academic_level: string | null;
  class_name: string | null;
  section: string | null;
  academic_year: string;
  photo_url: string | null;
  has_uploaded_photo: boolean;
  guardian_verified: boolean;
  is_profile_complete: boolean;
  can_be_enrolled: boolean;
}

export interface ClassroomCreateRequest {
  name: string;
  subject: string;
  grade_level: string;
  description?: string;
  teacher_name?: string;
}

export interface ClassroomUpdateRequest {
  name?: string;
  subject?: string;
  grade_level?: string;
  description?: string;
}

export interface ClassroomResponse {
  classroom_id: string;
  teacher_id: string;
  teacher_name: string;
  name: string;
  subject: string;
  grade_level: string;
  description: string;
  invitation_code: string;
  invitation_path: string;
  status: ClassroomStatus;
  student_count: number;
  created_at: string;
  updated_at: string;
}

export interface ClassroomListResponse {
  items: ClassroomResponse[];
  total: number;
}

export interface ClassroomInvitationPreviewResponse {
  classroom_name: string;
  subject: string;
  grade_level: string;
  description: string;
  teacher_name: string;
  invitation_code: string;
  is_active: boolean;
}

export interface ClassroomMemberResponse {
  membership_id: string;
  classroom_id: string;
  student_profile_id: string;
  student_code: string;
  student_name: string;
  roll_number?: string | null;
  class_name?: string | null;
  section?: string | null;
  academic_year?: string | null;
  status: EnrollmentStatus;
  enrolled_at: string;
}

export interface ClassroomMemberListResponse {
  items: ClassroomMemberResponse[];
  total: number;
}

export interface StudentClassroomSummaryResponse {
  classroom_id: string;
  name: string;
  subject: string;
  grade_level: string;
  description: string;
  teacher_name: string;
  status: ClassroomStatus;
  enrolled_at: string;
  membership_status: EnrollmentStatus;
}

export interface StudentClassroomListResponse {
  student_profile: StudentProfileResponse;
  items: StudentClassroomSummaryResponse[];
  total: number;
}

export interface ClassroomJoinResponse {
  classroom: StudentClassroomSummaryResponse;
  student_profile: StudentProfileResponse;
  membership_id: string;
}

export interface StudentNotificationResponse {
  notification_id: string;
  classroom_id: string;
  classroom_name: string;
  assignment_id: string;
  assignment_title: string;
  due_at: string | null;
  link_path: string;
  message: string;
  is_read: boolean;
  created_at: string;
  read_at: string | null;
}

export interface StudentNotificationListResponse {
  items: StudentNotificationResponse[];
  total: number;
  unread_count: number;
}

// ---------------------------------------------------------------------------
// Step 6.4: Teacher Tracking & Student Progress
// ---------------------------------------------------------------------------

export interface ClassroomAssignmentSummaryResponse {
  assignment_id: string;
  title: string;
  status: string;
  due_at: string | null;
  published_at: string | null;
  total_max_marks: number;
  allow_late_submissions: boolean;
  eligible_students: number;
  submitted_count: number;
  pending_count: number;
  late_count: number;
  awaiting_ocr_count: number;
  awaiting_review_count: number;
  reviewed_not_released_count: number;
  released_count: number;
}

export interface ClassroomOverviewResponse {
  classroom_id: string;
  classroom_name: string;
  subject: string;
  grade_level: string;
  total_enrolled_students: number;
  total_published_assignments: number;
  total_submissions: number;
  pending_submissions: number;
  late_submissions: number;
  awaiting_ocr_or_evaluation: number;
  awaiting_teacher_review: number;
  reviewed_not_released: number;
  released_results: number;
  assignments: ClassroomAssignmentSummaryResponse[];
}

export interface AssignmentTrackingRowResponse {
  student_profile_id: string | null;
  student_actor_id: string;
  student_name: string;
  student_code: string | null;
  submission_id: string | null;
  tracking_status: string;
  submitted_at: string | null;
  timeliness: string;
  ocr_evaluation_status: string;
  teacher_review_status: string;
  is_released: boolean;
  provisional_marks: number | null;
  confirmed_marks: number | null;
  max_marks: number;
}

export interface AssignmentTrackingResponse {
  assignment_id: string;
  title: string;
  classroom_id: string | null;
  classroom_name: string | null;
  status: string;
  due_at: string | null;
  due_timezone: string;
  allow_late_submissions: boolean;
  total_max_marks: number;
  eligible_students: number;
  submitted_count: number;
  pending_count: number;
  late_count: number;
  awaiting_review_count: number;
  released_count: number;
  items: AssignmentTrackingRowResponse[];
}

export interface StudentClassroomBriefResponse {
  classroom_id: string;
  name: string;
  subject: string;
  grade_level: string;
}

export interface StudentAssignmentHistoryItemResponse {
  assignment_id: string;
  assignment_title: string;
  classroom_id: string;
  classroom_name: string;
  due_at: string | null;
  submission_id: string | null;
  tracking_status: string;
  submitted_at: string | null;
  is_late: boolean;
  is_released: boolean;
  confirmed_marks: number | null;
  max_marks: number;
}

export interface TeacherStudentProgressResponse {
  student_profile_id: string;
  student_actor_id: string;
  student_code: string;
  student_name: string;
  enrolled_classrooms: StudentClassroomBriefResponse[];
  total_eligible_assignments: number;
  submitted_assignments: number;
  pending_assignments: number;
  late_submissions: number;
  reviewed_assignments: number;
  released_results: number;
  history: StudentAssignmentHistoryItemResponse[];
}

export interface StudentSelfProgressResponse {
  enrolled_classrooms: number;
  available_assignments: number;
  submitted_assignments: number;
  pending_assignments: number;
  late_submissions: number;
  awaiting_teacher_review: number;
  released_results: number;
}

export interface UpcomingDeadlineResponse {
  assignment_id: string;
  title: string;
  classroom_id: string | null;
  classroom_name: string | null;
  due_at: string;
  submitted_count: number;
  pending_count: number;
}

export interface TeacherInboxItemResponse {
  submission_id: string;
  student_profile_id: string | null;
  student_actor_id: string;
  student_name: string;
  student_code: string | null;
  assignment_id: string;
  assignment_title: string;
  classroom_id: string | null;
  classroom_name: string | null;
  submitted_at: string;
  is_late: boolean;
  evaluation_status: string;
  ocr_status: string;
  review_status: string;
  provisional_marks: number | null;
  confirmed_marks: number | null;
  max_marks: number;
}

export interface TeacherWorkbenchResponse {
  total_assignments: number;
  pending_submissions: number;
  awaiting_teacher_review: number;
  evaluated_submissions: number;
  recently_returned: number;
  upcoming_deadlines: UpcomingDeadlineResponse[];
  inbox: TeacherInboxItemResponse[];
  inbox_total: number;
}

// ---------------------------------------------------------------------------
// Digital Student Portfolio, Practical Examinations & Guardian Reports
// ---------------------------------------------------------------------------

export interface PortfolioIdentity {
  profile_id: string;
  actor_id: string;
  student_code: string;
  full_name: string;
  roll_number: string | null;
  class_name: string | null;
  section: string | null;
  academic_year: string;
  institution: string;
  admission_number: string | null;
}

export interface PortfolioAssignmentRecord {
  submission_id: string;
  assignment_id: string;
  assignment_title: string;
  subject: string;
  topic: string;
  classroom_name: string | null;
  teacher_id: string;
  teacher_name: string;
  academic_year: string;
  submitted_at: string;
  is_late: boolean;
  original_filename: string | null;
  version_number: number;
  previous_versions_count: number;
  evaluation_status: string;
  suggested_ai_marks: number | null;
  teacher_approved_marks: number | null;
  max_marks: number;
  teacher_feedback: string | null;
  is_approved: boolean;
  is_released: boolean;
  approved_at: string | null;
}

export interface PracticalCriterion {
  criterion_id: string;
  name: string;
  max_marks: number;
}

export interface PortfolioPracticalRecord {
  mark_id: string;
  practical_id: string;
  title: string;
  subject: string;
  exam_date: string;
  academic_year: string;
  criteria: PracticalCriterion[];
  criterion_marks: Record<string, number | null>;
  total_marks: number | null;
  max_marks: number;
  remarks: string;
  status: 'draft' | 'approved';
  teacher_id: string;
  approved_by: string | null;
  approved_at: string | null;
}

export interface StudentPortfolioResponse {
  identity: PortfolioIdentity;
  available_academic_years: string[];
  selected_academic_year: string;
  enrolled_classes: {
    classroom_id: string;
    name: string;
    subject: string;
    grade_level: string;
    teacher_name: string;
    enrolled_at: string;
  }[];
  assignment_history: PortfolioAssignmentRecord[];
  practical_records: PortfolioPracticalRecord[];
  academic_progress: {
    subject_performance: {
      subject: string;
      approved_assessments: number;
      earned_marks: number;
      max_marks: number;
      percentage: number;
    }[];
    completed_assignments: number;
    pending_assignments: number;
    approved_practicals: number;
    marks_over_time: {
      label: string;
      subject: string;
      date: string;
      earned_marks: number;
      max_marks: number;
      percentage: number;
      kind: 'assignment' | 'practical';
    }[];
    repeated_difficulties: string[];
    teacher_observations: string[];
    improvement_recommendations: string[];
  };
}

export interface PracticalAssessmentResponse {
  practical_id: string;
  classroom_id: string;
  teacher_id: string;
  title: string;
  subject: string;
  academic_year: string;
  exam_date: string;
  criteria: PracticalCriterion[];
  total_max_marks: number;
  status: 'draft' | 'open' | 'completed';
  created_at: string;
  updated_at: string;
}

export interface PracticalSheetEntry {
  student_profile_id: string;
  student_actor_id: string;
  student_code: string;
  student_name: string;
  roll_number: string | null;
  class_name: string | null;
  section: string | null;
  mark_id: string | null;
  criterion_marks: Record<string, number | null>;
  total_marks: number | null;
  max_marks: number;
  remarks: string;
  status: 'not_entered' | 'draft' | 'approved';
  approved_by: string | null;
  approved_at: string | null;
}

export interface PracticalSheetResponse {
  practical: PracticalAssessmentResponse;
  entries: PracticalSheetEntry[];
}

export interface GuardianLinkResponse {
  link_id: string;
  student_profile_id: string;
  guardian_name: string;
  guardian_email: string;
  relationship: string;
  is_verified: boolean;
  created_at: string;
}

export interface AcademicReportSummary {
  report_id: string;
  student_profile_id: string;
  academic_year: string;
  generated_by_teacher_id: string;
  teacher_remarks: string;
  created_at: string;
}

export interface ReportShareResponse {
  share_id: string;
  report_id: string;
  guardian_link_id: string;
  guardian_name: string;
  guardian_email: string;
  share_token: string;
  expires_at: string;
  revoked_at: string | null;
  created_at: string;
}

export type GuardianVerificationState =
  | 'pending_guardian_verification'
  | 'guardian_verified'
  | 'verification_expired'
  | 'verification_failed'
  | 'guardian_email_change_pending';

export interface GuardianVerificationStatusResponse {
  student_user_id: string;
  verification_id?: string;
  status: GuardianVerificationState;
  is_verified: boolean;
  guardian_name: string | null;
  masked_guardian_email: string | null;
  masked_guardian_whatsapp?: string | null;
  whatsapp_consent_granted?: boolean;
  expires_at: string | null;
  verified_at: string | null;
  can_complete_onboarding: boolean;
}

export interface GuardianVerificationActionResponse {
  verification_id: string;
  student_user_id: string;
  status: GuardianVerificationState;
  guardian_name: string;
  masked_guardian_email: string | null;
  masked_guardian_whatsapp?: string | null;
  whatsapp_consent_granted?: boolean;
  whatsapp_consent_timestamp?: string | null;
  whatsapp_service_active?: boolean;
  whatsapp_status_notice?: string;
  expires_at: string;
  verified_at: string | null;
  email_delivered: boolean;
  delivery_status?: 'NOT_CONFIGURED' | 'PENDING' | 'ACCEPTED' | 'FAILED';
  email_provider: string;
  delivery_message: string;
}

export interface GuardianWhatsAppContactResponse {
  has_guardian_link: boolean;
  link_id?: string;
  guardian_name: string | null;
  masked_guardian_whatsapp: string | null;
  has_whatsapp_number: boolean;
  whatsapp_consent_granted: boolean;
  whatsapp_consent_timestamp: string | null;
  whatsapp_consent_withdrawn_at: string | null;
  whatsapp_service_active: boolean;
  whatsapp_status_notice: string;
}

export interface GuardianVerificationConfirmResponse {
  verification_id: string;
  student_user_id: string;
  status: 'guardian_verified';
  guardian_name: string;
  masked_guardian_email: string | null;
  verified_at: string;
  message: string;
}

// ---------------------------------------------------------------------------
// Phase 1: Teacher Daily Desk
// ---------------------------------------------------------------------------

export interface TimetableEntryResponse {
  entry_id: string;
  teacher_id: string;
  classroom_id: string;
  classroom_name: string;
  subject: string;
  grade_level: string;
  day_of_week: number;
  day_name: string;
  start_time: string;
  end_time: string;
  timezone: string;
  room: string;
  lesson_topic: string;
  status: 'scheduled' | 'completed' | 'cancelled';
  enrolled_count: number;
}

export interface DailyDeskAttentionPriority {
  priority_rank: number;
  category: string;
  title: string;
  reason: string;
  target_tab: 'overview' | 'timetable' | 'attendance' | 'lessons' | 'work_queue' | 'attention' | 'notes';
  classroom_id: string | null;
}

export interface DailyDeskOverviewResponse {
  date: string;
  day_name: string;
  timezone: string;
  metrics: {
    todays_classes_count: number;
    total_enrolled_today: number;
    attendance_completed_today: number;
    attendance_total_classes_today: number;
    assignments_awaiting_review: number;
    pending_submissions: number;
    upcoming_deadlines_count: number;
    lessons_planned: number;
    lessons_completed: number;
    students_needing_attention: number;
    open_follow_ups: number;
    pending_practical_drafts: number;
  };
  todays_schedule: TimetableEntryResponse[];
  what_needs_attention: DailyDeskAttentionPriority[];
}

export interface AttendanceSheetEntry {
  student_profile_id: string;
  student_name: string;
  roll_number: string | null;
  student_id: string;
  status: 'present' | 'absent' | 'late' | null;
  note: string;
  recorded_by: string | null;
  updated_at: string | null;
}

export interface AttendanceSheetResponse {
  classroom_id: string;
  classroom_name: string;
  attendance_date: string;
  timezone: string;
  session_id: string | null;
  session_status: 'not_started' | 'draft' | 'completed';
  updated_by: string | null;
  updated_at: string | null;
  total_students: number;
  present_count: number;
  absent_count: number;
  late_count: number;
  unrecorded_count: number;
  entries: AttendanceSheetEntry[];
}

export interface LessonProgressResponse {
  lesson_id: string;
  classroom_id: string;
  classroom_name: string;
  teacher_id: string;
  subject: string;
  topic: string;
  learning_objective: string;
  planned_date: string;
  completed_date: string | null;
  status: 'not_started' | 'in_progress' | 'completed';
  teacher_notes: string;
}

export interface StudentAttentionSignalResponse {
  signal_key: string;
  signal_type: string;
  student_profile_id: string;
  student_name: string;
  roll_number: string | null;
  classroom_id: string;
  classroom_name: string;
  observed_evidence: string;
  period: string;
  why_surfaced: string;
  suggested_action: string;
  teacher_status: 'open' | 'acknowledged' | 'dismissed' | 'followup_created';
  teacher_note: string;
}

export interface TeacherDailyNoteResponse {
  note_id: string;
  teacher_id: string;
  classroom_id: string | null;
  classroom_name?: string | null;
  student_profile_id: string | null;
  student_name?: string | null;
  note_date: string;
  category:
    | 'observation'
    | 'revision'
    | 'student_support'
    | 'guardian_followup'
    | 'lesson_prep'
    | 'general';
  content: string;
  is_private: boolean;
  created_at: string;
}

export interface TeacherFollowUpResponse {
  followup_id: string;
  teacher_id: string;
  classroom_id: string | null;
  classroom_name?: string | null;
  student_profile_id: string | null;
  student_name?: string | null;
  signal_key?: string | null;
  title: string;
  details: string;
  due_date: string | null;
  status: 'open' | 'completed' | 'dismissed';
  completed_at: string | null;
  created_at: string;
}

export interface DailySummaryResponse {
  date: string;
  day_name: string;
  timezone: string;
  generated_at: string;
  metrics: DailyDeskOverviewResponse['metrics'];
  classes_scheduled: TimetableEntryResponse[];
  lessons_completed_today: LessonProgressResponse[];
  important_signals: {
    student_name: string;
    classroom_name: string;
    observed_evidence: string;
    suggested_action: string;
    teacher_status: string;
  }[];
  follow_up_actions: {
    title: string;
    status: string;
    due_date: string | null;
    classroom_name: string | null;
  }[];
  include_private_notes: boolean;
  private_notes: TeacherDailyNoteResponse[];
}

// ---------------------------------------------------------------------------
// Guardian Assignment Notifications (Email & WhatsApp)
// ---------------------------------------------------------------------------

export interface GuardianNotificationChannelCounts {
  total: number;
  sent: number;
  delivered: number;
  pending: number;
  failed: number;
  retryable_failed: number;
  not_configured: number;
  skipped: number;
}

export interface GuardianNotificationItem {
  notification_id: string;
  channel: 'email' | 'whatsapp';
  notification_type: string;
  status: 'PENDING' | 'PROCESSING' | 'ACCEPTED' | 'DELIVERED' | 'FAILED' | 'NOT_CONFIGURED' | 'SKIPPED';
  provider_name: string | null;
  provider_message_id: string | null;
  failure_reason: string | null;
  retry_count: number;
  can_retry: boolean;
}

export interface AssignmentGuardianNotificationsResponse {
  assignment_id: string;
  assignment_title: string;
  totals: GuardianNotificationChannelCounts;
  channels: {
    email: GuardianNotificationChannelCounts;
    whatsapp: GuardianNotificationChannelCounts;
  };
  items: GuardianNotificationItem[];
}

export interface RetryGuardianNotificationsResponse {
  retried: number;
  succeeded: number;
  still_failed: number;
}

export interface AssignmentReminderHistoryItem {
  reminder_id: string;
  assignment_id: string;
  assignment_title: string;
  student_profile_id: string;
  student_name: string;
  masked_guardian_email: string | null;
  reminder_type: 'before_deadline' | 'after_deadline';
  scheduled_for: string;
  sent_at: string | null;
  status: 'pending' | 'processing' | 'sent' | 'failed' | 'skipped' | 'cancelled';
  provider_name: string | null;
  failure_reason: string | null;
  retry_count: number;
  is_excused: boolean;
}

export interface AssignmentReminderHistoryResponse {
  items: AssignmentReminderHistoryItem[];
  total: number;
}

// ---------------------------------------------------------------------------
// Isolated AI Evaluation & Personalized Feedback Engine
// ---------------------------------------------------------------------------

export interface AIMistakeDiagnosis {
  student_wrote: string;
  exact_incorrect_step: string;
  what_is_wrong: string;
  why_it_is_wrong: string;
  underlying_concept: string;
  correct_answer: string;
  step_by_step_solution: string[];
  how_to_avoid_next_time: string;
  correct_portions?: string;
}

export interface AIQuestionEvaluationItem {
  eval_id: string;
  question_id: string;
  question_number: string;
  question_text: string;
  student_answer_text: string;
  status: string;
  suggested_marks: number;
  max_marks: number;
  math_verified: boolean;
  math_verification_notes: string;
  confidence: number | null;
  mistake_diagnosis: AIMistakeDiagnosis | null;
  marking_reasoning: string;
  recommended_next_step: string;
  is_uncertain: boolean;
  rubric_source?: 'teacher_rubric' | 'question_marks_and_instructions' | 'missing_criteria_needs_teacher_input';
  uncertainty_reason?: string;
  evaluation_state?: 'evaluated' | 'partially_evaluated' | 'requires_review';
  sympy_checked?: boolean;
  answer_correct?: boolean | null;
  working_steps?: string[];
  ocr_confidence?: number | null;
  teacher_corrected_ocr?: boolean;
}

export interface TeacherOCRCorrectionPayload {
  question_id: string;
  corrected_question_text?: string | null;
  corrected_student_answer: string;
  corrected_working_steps: string[];
  mark_as_unanswered?: boolean;
}

export interface AIReevaluationPayload {
  ocr_corrections?: TeacherOCRCorrectionPayload[];
  process_immediately?: boolean;
}

export interface AIEvaluationBundleResponse {
  job: {
    job_id: string;
    submission_id: string;
    assignment_id: string;
    student_actor_id: string;
    teacher_id: string;
    subject: string;
    attempt_number: number;
    status: string;
    model_name: string | null;
    error_message: string | null;
    retry_count: number;
    created_at: string;
    completed_at: string | null;
  };
  extraction: {
    page_count: number;
    has_unreadable_sections: boolean;
    raw_pages_text: string[];
  } | null;
  ai_question_evaluations: AIQuestionEvaluationItem[];
  ai_feedback_report: {
    overview: {
      suggested_marks: number;
      total_possible_marks: number;
      percentage: number;
      correct_count: number;
      partially_correct_count: number;
      incorrect_count: number;
      unanswered_count: number;
      needs_review_count: number;
    };
    conceptual_weaknesses: string[];
    strengths: string[];
    improvement_plan: {
      concepts_to_revise: string[];
      recommended_practice_topics: string[];
      practice_questions: { topic: string; question: string; hints: string[] }[];
      suggested_resources: string[];
    };
  } | null;
  teacher_review: {
    review_id: string;
    review_status: 'in_review' | 'approved' | 'rejected' | 'published';
    teacher_question_overrides: Record<
      string,
      {
        question_id: string;
        approved: boolean;
        rejected: boolean;
        final_marks: number;
        teacher_feedback: string;
        edited_correct_answer?: string | null;
      }
    >;
    final_total_marks: number | null;
    max_total_marks: number;
    teacher_comments: string;
    approved_at: string | null;
    published_at: string | null;
    guardian_notified_at: string | null;
  } | null;
  guardian_email_notification?: { sent: boolean; message?: string; reason?: string } | null;
}

export interface StudentApprovedFeedbackResponse {
  submission_id: string;
  assignment_id: string;
  subject: string;
  approved_at: string | null;
  published_at: string | null;
  final_marks: number;
  max_marks: number;
  percentage: number;
  teacher_comments: string;
  questions: {
    question_id: string;
    question_number: string;
    question_text: string;
    student_answer: string;
    status: string;
    final_marks: number;
    max_marks: number;
    teacher_feedback: string;
    mistake_diagnosis: AIMistakeDiagnosis | null;
    correct_answer: string | null;
    recommended_next_step: string;
  }[];
  conceptual_weaknesses: string[];
  strengths: string[];
  improvement_plan: {
    concepts_to_revise?: string[];
    recommended_practice_topics?: string[];
    practice_questions?: { topic: string; question: string; hints: string[] }[];
    suggested_resources?: string[];
  };
}

export interface AdminAIEvaluationHealthResponse {
  enabled: boolean;
  model: string;
  gemini_configured: boolean;
  job_counts_by_status: Record<string, number>;
}

export interface IndividualStudentReportPreview {
  generated_at: string;
  reporting_period: string;
  student: {
    profile_id: string;
    full_name: string;
    student_id: string;
    class_name: string | null;
    section: string | null;
    academic_year: string | null;
    institution: string | null;
    teacher_name: string | null;
  };
  performance_summary: {
    total_assignments: number;
    submitted_count: number;
    awaiting_review_count: number;
    approved_results_count: number;
    average_percentage: number | null;
    overall_summary: string;
  };
  assignments: {
    assignment_id: string;
    assignment_title: string;
    subject: string;
    submission_date: string | null;
    marks_obtained: number | null;
    total_marks: number;
    status: string;
  }[];
  learning_progress: {
    strong_topics: string[];
    topics_needing_improvement: string[];
    ai_assisted_suggestions: string[];
  };
  teacher_feedback: {
    approved_comments: string[];
    recommended_activities: string[];
  };
}

export interface ClassPerformanceReportResponse {
  assignment_id: string;
  assignment_title: string;
  subject: string;
  data_source_notice: string;
  teacher_confirmed_statistics: {
    approved_submission_count: number;
    pending_unapproved_ai_count: number;
    class_average_pct: number | null;
    highest_pct: number | null;
    lowest_pct: number | null;
    question_success_rates: {
      question_id: string;
      question_number: string;
      question_text: string;
      attempts: number;
      average_score_pct: number;
    }[];
    students_needing_support: {
      student_name: string;
      submission_id: string;
      final_marks: number;
      max_marks: number;
      percentage: number;
    }[];
  };
  ai_assisted_insights: {
    most_misunderstood_concepts: { concept: string; occurrences: number }[];
    common_calculation_errors: { error: string; occurrences: number }[];
    concepts_requiring_reteaching: string[];
  };
}
