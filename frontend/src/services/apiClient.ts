/**
 * Centralized API client for the NyayaMath AI FastAPI backend.
 *
 * - Configurable base URL via VITE_API_BASE_URL (default http://127.0.0.1:8000).
 * - Attaches development identity headers ONLY when an active DemoActor is passed.
 * - Parses structured backend ErrorResponse payloads safely without leaking secrets.
 */

import { supabase } from '../lib/supabaseClient';
import type {
  AcademicReportSummary,
  ApiErrorPayload,
  AssignmentCreateRequest,
  AssignmentListResponse,
  AssignmentPDFExtractionResponse,
  AssignmentResponse,
  AssignmentStatus,
  AssignmentTrackingResponse,
  AssignmentGuardianNotificationsResponse,
  AssignmentReminderHistoryResponse,
  AIEvaluationBundleResponse,
  AdminAIEvaluationHealthResponse,
  ClassPerformanceReportResponse,
  IndividualStudentReportPreview,
  RetryGuardianNotificationsResponse,
  StudentApprovedFeedbackResponse,
  AttendanceSheetResponse,
  ClassroomCreateRequest,
  ClassroomInvitationPreviewResponse,
  ClassroomJoinResponse,
  ClassroomListResponse,
  ClassroomMemberListResponse,
  ClassroomOverviewResponse,
  ClassroomResponse,
  ClassroomStatus,
  ClassroomUpdateRequest,
  DailyDeskOverviewResponse,
  DailySummaryResponse,
  DemoActor,
  GuardianLinkResponse,
  GuardianVerificationActionResponse,
  GuardianVerificationConfirmResponse,
  GuardianVerificationStatusResponse,
  GuardianWhatsAppContactResponse,
  HealthResponse,
  LessonProgressResponse,
  PracticalAssessmentResponse,
  PracticalCriterion,
  PracticalSheetResponse,
  ReportShareResponse,
  StudentAttentionSignalResponse,
  StudentClassroomListResponse,
  StudentClassroomSummaryResponse,
  StudentIdentityUpdateRequest,
  StudentNotificationListResponse,
  StudentNotificationResponse,
  StudentPortfolioResponse,
  StudentProfileResponse,
  StudentResultListResponse,
  StudentResultResponse,
  StudentSelfProgressResponse,
  StudentSubmissionListResponse,
  SubmissionStudentResponse,
  SubmissionTeacherResponse,
  SubmissionUploadResponse,
  SystemInfoResponse,
  TeacherDailyNoteResponse,
  TeacherFollowUpResponse,
  TeacherReleaseResponse,
  TeacherReviewPackageResponse,
  TeacherReviewSubmitRequest,
  TeacherStudentPreviewResponse,
  TeacherStudentProgressResponse,
  TeacherSubmissionListResponse,
  TeacherWorkbenchResponse,
  TimetableEntryResponse,
} from '../types/api';

const rawBaseUrl =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ??
  (import.meta.env.DEV ? 'http://127.0.0.1:8000' : '');

export const API_BASE_URL = rawBaseUrl.replace(/\/+$/, '');

export class ApiError extends Error {
  status: number;
  code: string;
  detail: string;
  fieldErrors: { field: string; message: string }[];

  constructor(
    status: number,
    code: string,
    detail: string,
    fieldErrors: { field: string; message: string }[] = []
  ) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.detail = detail;
    this.fieldErrors = fieldErrors;
  }
}

async function getSupabaseAccessToken(): Promise<string | null> {
  if (!supabase) return null;
  try {
    const { data } = await supabase.auth.getSession();
    return data.session?.access_token ?? null;
  } catch {
    return null;
  }
}

async function buildHeaders(
  actor: DemoActor | null,
  extra: Record<string, string> = {},
  overrideToken?: string | null
): Promise<{ headers: Record<string, string>; usedBearer: boolean }> {
  const headers: Record<string, string> = { ...extra };
  const token = overrideToken !== undefined ? overrideToken : await getSupabaseAccessToken();
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
    return { headers, usedBearer: true };
  }
  if (actor) {
    headers['X-Dev-Actor-Id'] = actor.actorId;
    headers['X-Dev-Actor-Role'] = actor.role;
  }
  return { headers, usedBearer: false };
}

async function parseErrorResponse(response: Response): Promise<ApiError> {
  try {
    const body = (await response.json()) as Partial<ApiErrorPayload>;
    const detail =
      typeof body.detail === 'string' && body.detail.trim()
        ? body.detail
        : `Request failed with status ${response.status}.`;
    const code = typeof body.error === 'string' ? body.error : 'http_error';
    const fieldErrors = Array.isArray(body.errors)
      ? body.errors.map((e) => ({ field: e.field, message: e.message }))
      : [];
    return new ApiError(response.status, code, detail, fieldErrors);
  } catch {
    return new ApiError(
      response.status,
      'http_error',
      `Request failed with HTTP ${response.status}.`
    );
  }
}

async function requestJson<T>(
  path: string,
  options: {
    method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
    actor?: DemoActor | null;
    body?: unknown;
    formData?: FormData;
  } = {}
): Promise<T> {
  const { method = 'GET', actor = null, body, formData } = options;
  const contentTypeExtra: Record<string, string> = formData
    ? {}
    : body !== undefined
      ? { 'Content-Type': 'application/json' }
      : {};
  const { headers, usedBearer } = await buildHeaders(actor, contentTypeExtra);

  const runFetch = (reqHeaders: Record<string, string>) =>
    fetch(`${API_BASE_URL}${path}`, {
      method,
      headers: reqHeaders,
      body: formData ? formData : body !== undefined ? JSON.stringify(body) : undefined,
    });

  let response: Response;
  try {
    response = await runFetch(headers);
  } catch {
    throw new ApiError(
      0,
      'network_error',
      `Unable to reach Classora backend at ${API_BASE_URL || window.location.origin}. Confirm the FastAPI server is running.`
    );
  }

  // Handle expired Supabase JWT gracefully: refresh once, retry, or sign out cleanly
  if (response.status === 401 && usedBearer && supabase) {
    try {
      const { data: refreshed } = await supabase.auth.refreshSession();
      const freshToken = refreshed.session?.access_token ?? null;
      if (freshToken) {
        const retryBuilt = await buildHeaders(actor, contentTypeExtra, freshToken);
        response = await runFetch(retryBuilt.headers);
      } else {
        await supabase.auth.signOut();
      }
    } catch {
      await supabase.auth.signOut();
    }
  }

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  return (await response.json()) as T;
}

export const apiClient = {
  // Health, System & Auth Provisioning
  getHealth: () => requestJson<HealthResponse>('/api/v1/health'),
  getSystemInfo: () => requestJson<SystemInfoResponse>('/api/v1/system/info'),
  getAuthMe: () =>
    requestJson<{ actor_id: string; role: string | null; auth_source: string; email: string | null }>(
      '/api/v1/auth/me'
    ),
  provisionInitialRole: (role: 'student' | 'teacher') =>
    requestJson<{ actor_id: string; role: string | null; auth_source: string; email: string | null }>(
      '/api/v1/auth/role',
      { method: 'POST', body: { role } }
    ),

  /**
   * Probe whether the backend currently permits development identity headers.
   * Only called when system info confirms `environment === 'development'`.
   */
  async probeDevIdentityEnabled(): Promise<boolean> {
    try {
      const response = await fetch(`${API_BASE_URL}/api/v1/assignments`, {
        method: 'GET',
        headers: {
          'X-Dev-Actor-Id': 'dev_probe_student',
          'X-Dev-Actor-Role': 'student',
        },
      });
      return response.status === 200;
    } catch {
      return false;
    }
  },

  // Assignments
  listAssignments: (actor: DemoActor, classroomId?: string) => {
    const qs = classroomId ? `?classroom_id=${encodeURIComponent(classroomId)}` : '';
    return requestJson<AssignmentListResponse>(`/api/v1/assignments${qs}`, { actor });
  },

  getAssignment: (actor: DemoActor, assignmentId: string) =>
    requestJson<AssignmentResponse>(
      `/api/v1/assignments/${encodeURIComponent(assignmentId)}`,
      { actor }
    ),

  createAssignment: (actor: DemoActor, payload: AssignmentCreateRequest) =>
    requestJson<AssignmentResponse>('/api/v1/assignments', {
      method: 'POST',
      actor,
      body: payload,
    }),

  extractAssignmentQuestionsFromPdf: (actor: DemoActor, file: File) => {
    const formData = new FormData();
    formData.append('file', file);
    return requestJson<AssignmentPDFExtractionResponse>(
      '/api/v1/assignments/extract-from-pdf',
      {
        method: 'POST',
        actor,
        formData,
      }
    );
  },

  updateAssignmentStatus: (
    actor: DemoActor,
    assignmentId: string,
    status: AssignmentStatus
  ) =>
    requestJson<AssignmentResponse>(
      `/api/v1/assignments/${encodeURIComponent(assignmentId)}/status`,
      {
        method: 'PATCH',
        actor,
        body: { status },
      }
    ),

  // Submissions (PDF, single image, or ordered multiple images)
  submitAssignmentDocument: (
    actor: DemoActor,
    assignmentId: string,
    fileOrFiles: File | File[]
  ) => {
    const formData = new FormData();
    const list = Array.isArray(fileOrFiles) ? fileOrFiles : [fileOrFiles];
    if (list.length === 1 && list[0]) {
      formData.append('file', list[0]);
    } else {
      for (const f of list) {
        formData.append('files', f);
      }
    }
    return requestJson<SubmissionUploadResponse>(
      `/api/v1/assignments/${encodeURIComponent(assignmentId)}/submissions`,
      {
        method: 'POST',
        actor,
        formData,
      }
    );
  },

  getSubmission: (actor: DemoActor, submissionId: string) =>
    requestJson<SubmissionTeacherResponse | SubmissionStudentResponse>(
      `/api/v1/submissions/${encodeURIComponent(submissionId)}`,
      { actor }
    ),

  listAssignmentSubmissions: (actor: DemoActor, assignmentId: string) =>
    requestJson<TeacherSubmissionListResponse>(
      `/api/v1/assignments/${encodeURIComponent(assignmentId)}/submissions`,
      { actor }
    ),

  listMySubmissions: (actor: DemoActor) =>
    requestJson<StudentSubmissionListResponse>('/api/v1/students/me/submissions', {
      actor,
    }),

  // Teacher Review
  getTeacherReviewQueue: (actor: DemoActor) =>
    requestJson<TeacherSubmissionListResponse>('/api/v1/teacher/review-queue', {
      actor,
    }),

  getTeacherReviewPackage: (actor: DemoActor, submissionId: string) =>
    requestJson<TeacherReviewPackageResponse>(
      `/api/v1/teacher/submissions/${encodeURIComponent(submissionId)}/review-package`,
      { actor }
    ),

  startTeacherReview: (actor: DemoActor, submissionId: string) =>
    requestJson<SubmissionTeacherResponse>(
      `/api/v1/teacher/submissions/${encodeURIComponent(submissionId)}/review/start`,
      { method: 'POST', actor }
    ),

  submitTeacherReview: (
    actor: DemoActor,
    submissionId: string,
    payload: TeacherReviewSubmitRequest
  ) =>
    requestJson<SubmissionTeacherResponse>(
      `/api/v1/teacher/submissions/${encodeURIComponent(submissionId)}/review`,
      { method: 'POST', actor, body: payload }
    ),

  approveTeacherReview: (actor: DemoActor, submissionId: string) =>
    requestJson<SubmissionTeacherResponse>(
      `/api/v1/teacher/submissions/${encodeURIComponent(submissionId)}/review/approve`,
      { method: 'POST', actor }
    ),

  reopenTeacherReview: (actor: DemoActor, submissionId: string) =>
    requestJson<SubmissionTeacherResponse>(
      `/api/v1/teacher/submissions/${encodeURIComponent(submissionId)}/review/reopen`,
      { method: 'POST', actor }
    ),

  releaseTeacherResult: (actor: DemoActor, submissionId: string) =>
    requestJson<TeacherReleaseResponse>(
      `/api/v1/teacher/submissions/${encodeURIComponent(submissionId)}/review/release`,
      { method: 'POST', actor }
    ),

  // Document Binary Retrieval
  async fetchDocumentBlob(
    actor: DemoActor,
    submissionId: string,
    asTeacher: boolean
  ): Promise<{ blob: Blob; contentType: string }> {
    const path = asTeacher
      ? `/api/v1/teacher/submissions/${encodeURIComponent(submissionId)}/document`
      : `/api/v1/submissions/${encodeURIComponent(submissionId)}/document`;

    let response: Response;
    try {
      const { headers } = await buildHeaders(actor);
      response = await fetch(`${API_BASE_URL}${path}`, {
        method: 'GET',
        headers,
      });
    } catch {
      throw new ApiError(0, 'network_error', 'Unable to fetch original document.');
    }

    if (!response.ok) {
      throw await parseErrorResponse(response);
    }

    const blob = await response.blob();
    const contentType = response.headers.get('content-type') || blob.type || 'application/octet-stream';
    return { blob, contentType };
  },

  async fetchSubmissionPageImage(
    actor: DemoActor,
    submissionId: string,
    pageNumber: number
  ): Promise<{ blob: Blob; contentType: string }> {
    const path = `/api/v1/submissions/${encodeURIComponent(submissionId)}/pages/${pageNumber}`;
    let response: Response;
    try {
      const { headers } = await buildHeaders(actor);
      response = await fetch(`${API_BASE_URL}${path}`, {
        method: 'GET',
        headers,
      });
    } catch {
      throw new ApiError(0, 'network_error', `Unable to load page ${pageNumber} preview.`);
    }
    if (!response.ok) {
      throw await parseErrorResponse(response);
    }
    const blob = await response.blob();
    const contentType = response.headers.get('content-type') || blob.type || 'image/png';
    return { blob, contentType };
  },

  // Student Released Results
  listMyResults: (actor: DemoActor) =>
    requestJson<StudentResultListResponse>('/api/v1/students/me/results', {
      actor,
    }),

  getMyResult: (actor: DemoActor, submissionId: string) =>
    requestJson<StudentResultResponse>(
      `/api/v1/students/me/results/${encodeURIComponent(submissionId)}`,
      { actor }
    ),

  // Student Permanent Identity & Classrooms
  getMyStudentProfile: (actor: DemoActor) =>
    requestJson<StudentProfileResponse>(
      `/api/v1/students/me/profile?display_name=${encodeURIComponent(actor.label)}`,
      { actor }
    ),

  createClassroom: (actor: DemoActor, payload: ClassroomCreateRequest) =>
    requestJson<ClassroomResponse>('/api/v1/classrooms', {
      method: 'POST',
      actor,
      body: { ...payload, teacher_name: payload.teacher_name || actor.label },
    }),

  listTeacherClassrooms: (actor: DemoActor) =>
    requestJson<ClassroomListResponse>('/api/v1/classrooms', { actor }),

  getClassroomDetails: (actor: DemoActor, classroomId: string) =>
    requestJson<ClassroomResponse>(
      `/api/v1/classrooms/${encodeURIComponent(classroomId)}`,
      { actor }
    ),

  updateClassroom: (
    actor: DemoActor,
    classroomId: string,
    payload: ClassroomUpdateRequest
  ) =>
    requestJson<ClassroomResponse>(
      `/api/v1/classrooms/${encodeURIComponent(classroomId)}`,
      { method: 'PATCH', actor, body: payload }
    ),

  updateClassroomStatus: (
    actor: DemoActor,
    classroomId: string,
    status: ClassroomStatus
  ) =>
    requestJson<ClassroomResponse>(
      `/api/v1/classrooms/${encodeURIComponent(classroomId)}/status`,
      { method: 'PATCH', actor, body: { status } }
    ),

  regenerateClassroomCode: (actor: DemoActor, classroomId: string) =>
    requestJson<ClassroomResponse>(
      `/api/v1/classrooms/${encodeURIComponent(classroomId)}/regenerate-code`,
      { method: 'POST', actor }
    ),

  listClassroomMembers: (actor: DemoActor, classroomId: string, query?: string) => {
    const qs = query && query.trim() ? `?q=${encodeURIComponent(query.trim())}` : '';
    return requestJson<ClassroomMemberListResponse>(
      `/api/v1/classrooms/${encodeURIComponent(classroomId)}/members${qs}`,
      { actor }
    );
  },

  previewClassroomInvitation: (invitationCode: string) =>
    requestJson<ClassroomInvitationPreviewResponse>(
      `/api/v1/classrooms/invitations/${encodeURIComponent(invitationCode.trim())}`
    ),

  joinClassroom: (actor: DemoActor, invitationCode: string) =>
    requestJson<ClassroomJoinResponse>(
      `/api/v1/classrooms/invitations/${encodeURIComponent(invitationCode.trim())}/join`,
      {
        method: 'POST',
        actor,
        body: { display_name: actor.label },
      }
    ),

  listMyClassrooms: (actor: DemoActor) =>
    requestJson<StudentClassroomListResponse>('/api/v1/students/me/classrooms', {
      actor,
    }),

  getMyClassroomDetails: (actor: DemoActor, classroomId: string) =>
    requestJson<StudentClassroomSummaryResponse>(
      `/api/v1/students/me/classrooms/${encodeURIComponent(classroomId)}`,
      { actor }
    ),

  // Student In-App Notifications
  listMyNotifications: (actor: DemoActor, unreadOnly = false) =>
    requestJson<StudentNotificationListResponse>(
      `/api/v1/students/me/notifications${unreadOnly ? '?unread_only=true' : ''}`,
      { actor }
    ),

  markNotificationRead: (actor: DemoActor, notificationId: string) =>
    requestJson<StudentNotificationResponse>(
      `/api/v1/students/me/notifications/${encodeURIComponent(notificationId)}/read`,
      { method: 'POST', actor }
    ),

  async fetchAssignmentSourcePdfBlob(
    actor: DemoActor,
    assignmentId: string
  ): Promise<Blob> {
    let response: Response;
    try {
      const { headers } = await buildHeaders(actor);
      response = await fetch(
        `${API_BASE_URL}/api/v1/assignments/${encodeURIComponent(assignmentId)}/source-document`,
        {
          method: 'GET',
          headers,
        }
      );
    } catch {
      throw new ApiError(0, 'network_error', 'Unable to fetch assignment PDF.');
    }
    if (!response.ok) {
      throw await parseErrorResponse(response);
    }
    return await response.blob();
  },

  // Step 6.4 & Phase B: Workbench, Tracking & Progress
  getTeacherWorkbench: (
    actor: DemoActor,
    params: {
      q?: string;
      classroomId?: string;
      statusFilter?: string;
      reviewStatus?: string;
      sort?: 'newest' | 'oldest' | 'student';
    } = {}
  ) => {
    const qs = new URLSearchParams();
    if (params.q?.trim()) qs.set('q', params.q.trim());
    if (params.classroomId?.trim()) qs.set('classroom_id', params.classroomId.trim());
    if (params.statusFilter?.trim()) qs.set('status_filter', params.statusFilter.trim());
    if (params.reviewStatus?.trim()) qs.set('review_status', params.reviewStatus.trim());
    if (params.sort) qs.set('sort', params.sort);
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return requestJson<TeacherWorkbenchResponse>(`/api/v1/teacher/workbench${suffix}`, {
      actor,
    });
  },

  getClassroomOverview: (actor: DemoActor, classroomId: string) =>
    requestJson<ClassroomOverviewResponse>(
      `/api/v1/teacher/classrooms/${encodeURIComponent(classroomId)}/overview`,
      { actor }
    ),

  getAssignmentTracking: (
    actor: DemoActor,
    assignmentId: string,
    params: {
      q?: string;
      statusFilter?: string;
      timeliness?: string;
      sort?: 'asc' | 'desc';
    } = {}
  ) => {
    const qs = new URLSearchParams();
    if (params.q?.trim()) qs.set('q', params.q.trim());
    if (params.statusFilter?.trim()) qs.set('status_filter', params.statusFilter.trim());
    if (params.timeliness?.trim()) qs.set('timeliness', params.timeliness.trim());
    if (params.sort) qs.set('sort', params.sort);
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return requestJson<AssignmentTrackingResponse>(
      `/api/v1/teacher/assignments/${encodeURIComponent(assignmentId)}/tracking${suffix}`,
      { actor }
    );
  },

  getTeacherStudentProgress: (actor: DemoActor, studentProfileId: string) =>
    requestJson<TeacherStudentProgressResponse>(
      `/api/v1/teacher/students/${encodeURIComponent(studentProfileId)}/progress`,
      { actor }
    ),

  getMyStudentProgress: (actor: DemoActor) =>
    requestJson<StudentSelfProgressResponse>('/api/v1/students/me/progress', {
      actor,
    }),

  // Verified Student Identity
  updateMyStudentProfile: (actor: DemoActor, payload: StudentIdentityUpdateRequest) =>
    requestJson<StudentProfileResponse>('/api/v1/students/me/profile', {
      method: 'PUT',
      actor,
      body: payload,
    }),

  // Permanent Digital Student Portfolio
  getMyDigitalPortfolio: (actor: DemoActor, academicYear?: string) => {
    const qs = academicYear ? `?academic_year=${encodeURIComponent(academicYear)}` : '';
    return requestJson<StudentPortfolioResponse>(`/api/v1/students/me/portfolio${qs}`, {
      actor,
    });
  },

  getTeacherStudentPortfolio: (
    actor: DemoActor,
    studentProfileId: string,
    academicYear?: string
  ) => {
    const qs = academicYear ? `?academic_year=${encodeURIComponent(academicYear)}` : '';
    return requestJson<StudentPortfolioResponse>(
      `/api/v1/teacher/students/${encodeURIComponent(studentProfileId)}/portfolio${qs}`,
      { actor }
    );
  },

  // Practical Examination Mark Management
  createPractical: (
    actor: DemoActor,
    classroomId: string,
    payload: {
      title: string;
      subject: string;
      academic_year: string;
      exam_date: string;
      criteria: PracticalCriterion[];
      status?: 'draft' | 'open' | 'completed';
    }
  ) =>
    requestJson<PracticalAssessmentResponse>(
      `/api/v1/classrooms/${encodeURIComponent(classroomId)}/practicals`,
      { method: 'POST', actor, body: payload }
    ),

  listClassroomPracticals: (actor: DemoActor, classroomId: string) =>
    requestJson<{ items: PracticalAssessmentResponse[]; total: number }>(
      `/api/v1/classrooms/${encodeURIComponent(classroomId)}/practicals`,
      { actor }
    ),

  getPracticalSheet: (actor: DemoActor, practicalId: string) =>
    requestJson<PracticalSheetResponse>(
      `/api/v1/practicals/${encodeURIComponent(practicalId)}/sheet`,
      { actor }
    ),

  savePracticalMarks: (
    actor: DemoActor,
    practicalId: string,
    studentProfileId: string,
    payload: {
      criterion_marks: Record<string, number | null>;
      remarks: string;
      approve: boolean;
      correction_reason?: string;
    }
  ) =>
    requestJson<Record<string, unknown>>(
      `/api/v1/practicals/${encodeURIComponent(practicalId)}/marks/${encodeURIComponent(studentProfileId)}`,
      { method: 'PUT', actor, body: payload }
    ),

  // Guardian Links, Progress Reports & Controlled Sharing
  linkGuardian: (
    actor: DemoActor,
    studentProfileId: string,
    payload: { guardian_name: string; guardian_email: string; relationship: string }
  ) =>
    requestJson<GuardianLinkResponse>(
      `/api/v1/teacher/students/${encodeURIComponent(studentProfileId)}/guardians`,
      { method: 'POST', actor, body: payload }
    ),

  listGuardians: (actor: DemoActor, studentProfileId: string) =>
    requestJson<{ items: GuardianLinkResponse[]; total: number }>(
      `/api/v1/teacher/students/${encodeURIComponent(studentProfileId)}/guardians`,
      { actor }
    ),

  generateStudentReport: (
    actor: DemoActor,
    studentProfileId: string,
    payload: { academic_year?: string; classroom_id?: string; teacher_remarks?: string }
  ) =>
    requestJson<Record<string, unknown>>(
      `/api/v1/teacher/students/${encodeURIComponent(studentProfileId)}/reports`,
      { method: 'POST', actor, body: payload }
    ),

  listStudentReports: (actor: DemoActor, studentProfileId: string) =>
    requestJson<{ items: AcademicReportSummary[]; total: number }>(
      `/api/v1/teacher/students/${encodeURIComponent(studentProfileId)}/reports`,
      { actor }
    ),

  async downloadReportPdfBlob(actor: DemoActor, reportId: string): Promise<Blob> {
    const { headers } = await buildHeaders(actor);
    const response = await fetch(
      `${API_BASE_URL}/api/v1/reports/${encodeURIComponent(reportId)}/pdf`,
      { method: 'GET', headers }
    );
    if (!response.ok) {
      throw await parseErrorResponse(response);
    }
    return await response.blob();
  },

  createReportShare: (
    actor: DemoActor,
    reportId: string,
    payload: { guardian_link_id: string; expires_in_days?: number }
  ) =>
    requestJson<ReportShareResponse>(
      `/api/v1/reports/${encodeURIComponent(reportId)}/shares`,
      { method: 'POST', actor, body: payload }
    ),

  revokeReportShare: (actor: DemoActor, shareId: string) =>
    requestJson<{ share_id: string; revoked_at: string }>(
      `/api/v1/report-shares/${encodeURIComponent(shareId)}/revoke`,
      { method: 'POST', actor }
    ),

  // Mandatory Guardian Email Verification
  getGuardianVerificationStatus: (actor?: DemoActor | null) =>
    requestJson<GuardianVerificationStatusResponse>('/api/v1/guardian-verification/status', {
      actor: actor ?? null,
    }),

  initiateGuardianVerification: (
    payload: {
      student_name: string;
      guardian_name: string;
      guardian_email: string;
      guardian_whatsapp_number?: string | null;
      whatsapp_consent_granted?: boolean;
    },
    actor?: DemoActor | null
  ) =>
    requestJson<GuardianVerificationActionResponse>('/api/v1/guardian-verification/initiate', {
      method: 'POST',
      actor: actor ?? null,
      body: payload,
    }),

  getGuardianWhatsAppContact: (actor?: DemoActor | null) =>
    requestJson<GuardianWhatsAppContactResponse>('/api/v1/guardian-verification/whatsapp-contact', {
      actor: actor ?? null,
    }),

  updateGuardianWhatsAppContact: (
    payload: {
      guardian_whatsapp_number: string;
      whatsapp_consent_granted: boolean;
      guardian_name?: string | null;
      guardian_email?: string | null;
    },
    actor?: DemoActor | null
  ) =>
    requestJson<GuardianWhatsAppContactResponse>('/api/v1/guardian-verification/whatsapp-contact', {
      method: 'PUT',
      actor: actor ?? null,
      body: payload,
    }),

  withdrawGuardianWhatsAppConsent: (actor?: DemoActor | null) =>
    requestJson<GuardianWhatsAppContactResponse>(
      '/api/v1/guardian-verification/whatsapp-consent/withdraw',
      {
        method: 'POST',
        actor: actor ?? null,
      }
    ),

  resendGuardianVerification: (actor?: DemoActor | null) =>
    requestJson<GuardianVerificationActionResponse>('/api/v1/guardian-verification/resend', {
      method: 'POST',
      actor: actor ?? null,
    }),

  changeGuardianEmail: (
    payload: { guardian_name: string; guardian_email: string },
    actor?: DemoActor | null
  ) =>
    requestJson<GuardianVerificationActionResponse>('/api/v1/guardian-verification/change-email', {
      method: 'POST',
      actor: actor ?? null,
      body: payload,
    }),

  confirmGuardianVerification: (payload: { token: string; student_user_id?: string | null }) =>
    requestJson<GuardianVerificationConfirmResponse>('/api/v1/guardian-verification/confirm', {
      method: 'POST',
      body: payload,
    }),

  // Student Profile Photo & Teacher Student-ID Enrollment
  uploadMyStudentPhoto: (actor: DemoActor, file: File) => {
    const formData = new FormData();
    formData.append('file', file);
    return requestJson<StudentProfileResponse>('/api/v1/students/me/photo', {
      method: 'POST',
      actor,
      formData,
    });
  },

  async fetchStudentPhotoBlob(actor: DemoActor, studentProfileId: string): Promise<Blob> {
    const { headers } = await buildHeaders(actor);
    const response = await fetch(
      `${API_BASE_URL}/api/v1/students/${encodeURIComponent(studentProfileId)}/photo`,
      { method: 'GET', headers }
    );
    if (!response.ok) {
      throw await parseErrorResponse(response);
    }
    return await response.blob();
  },

  lookupStudentById: (actor: DemoActor, studentId: string) =>
    requestJson<TeacherStudentPreviewResponse>(
      `/api/v1/teacher/students/lookup?student_id=${encodeURIComponent(studentId.trim())}`,
      { actor }
    ),

  enrollStudentByTeacher: (actor: DemoActor, classroomId: string, studentId: string) =>
    requestJson<ClassroomMemberListResponse['items'][number]>(
      `/api/v1/classrooms/${encodeURIComponent(classroomId)}/enroll-student`,
      { method: 'POST', actor, body: { student_id: studentId.trim() } }
    ),

  // Phase 1: Teacher Daily Desk
  getDailyDeskOverview: (actor: DemoActor, date?: string) => {
    const qs = date ? `?date=${encodeURIComponent(date)}` : '';
    return requestJson<DailyDeskOverviewResponse>(`/api/v1/teacher/daily-desk/overview${qs}`, {
      actor,
    });
  },

  getDailySummary: (actor: DemoActor, date?: string, includePrivateNotes = false) => {
    const params = new URLSearchParams();
    if (date) params.set('date', date);
    if (includePrivateNotes) params.set('include_private_notes', 'true');
    const qs = params.toString() ? `?${params.toString()}` : '';
    return requestJson<DailySummaryResponse>(`/api/v1/teacher/daily-desk/summary${qs}`, {
      actor,
    });
  },

  listTimetable: (actor: DemoActor, dayOfWeek?: number) => {
    const qs = dayOfWeek !== undefined ? `?day_of_week=${dayOfWeek}` : '';
    return requestJson<{ items: TimetableEntryResponse[]; total: number; timezone: string }>(
      `/api/v1/teacher/daily-desk/timetable${qs}`,
      { actor }
    );
  },

  createTimetableEntry: (
    actor: DemoActor,
    payload: {
      classroom_id: string;
      day_of_week: number;
      start_time: string;
      end_time: string;
      room?: string;
      lesson_topic?: string;
      status?: 'scheduled' | 'completed' | 'cancelled';
    }
  ) =>
    requestJson<TimetableEntryResponse>('/api/v1/teacher/daily-desk/timetable', {
      method: 'POST',
      actor,
      body: payload,
    }),

  updateTimetableEntry: (
    actor: DemoActor,
    entryId: string,
    payload: Partial<{
      day_of_week: number;
      start_time: string;
      end_time: string;
      room: string;
      lesson_topic: string;
      status: 'scheduled' | 'completed' | 'cancelled';
    }>
  ) =>
    requestJson<TimetableEntryResponse>(
      `/api/v1/teacher/daily-desk/timetable/${encodeURIComponent(entryId)}`,
      { method: 'PATCH', actor, body: payload }
    ),

  deleteTimetableEntry: async (actor: DemoActor, entryId: string): Promise<void> => {
    const { headers } = await buildHeaders(actor);
    const resp = await fetch(
      `${API_BASE_URL}/api/v1/teacher/daily-desk/timetable/${encodeURIComponent(entryId)}`,
      { method: 'DELETE', headers }
    );
    if (!resp.ok) {
      throw await parseErrorResponse(resp);
    }
  },

  getAttendanceSheet: (actor: DemoActor, classroomId: string, date: string) =>
    requestJson<AttendanceSheetResponse>(
      `/api/v1/teacher/daily-desk/attendance/${encodeURIComponent(classroomId)}?date=${encodeURIComponent(date)}`,
      { actor }
    ),

  saveAttendanceSheet: (
    actor: DemoActor,
    classroomId: string,
    date: string,
    payload: {
      records: { student_profile_id: string; status: 'present' | 'absent' | 'late' | null; note: string }[];
      session_status?: 'draft' | 'completed';
    }
  ) =>
    requestJson<AttendanceSheetResponse>(
      `/api/v1/teacher/daily-desk/attendance/${encodeURIComponent(classroomId)}?date=${encodeURIComponent(date)}`,
      { method: 'PUT', actor, body: payload }
    ),

  listLessons: (actor: DemoActor, classroomId?: string) => {
    const qs = classroomId ? `?classroom_id=${encodeURIComponent(classroomId)}` : '';
    return requestJson<{ items: LessonProgressResponse[]; total: number }>(
      `/api/v1/teacher/daily-desk/lessons${qs}`,
      { actor }
    );
  },

  createLesson: (
    actor: DemoActor,
    payload: {
      classroom_id: string;
      topic: string;
      learning_objective?: string;
      planned_date: string;
      status?: 'not_started' | 'in_progress' | 'completed';
      teacher_notes?: string;
    }
  ) =>
    requestJson<LessonProgressResponse>('/api/v1/teacher/daily-desk/lessons', {
      method: 'POST',
      actor,
      body: payload,
    }),

  updateLesson: (
    actor: DemoActor,
    lessonId: string,
    payload: Partial<{
      topic: string;
      learning_objective: string;
      planned_date: string;
      completed_date: string;
      status: 'not_started' | 'in_progress' | 'completed';
      teacher_notes: string;
    }>
  ) =>
    requestJson<LessonProgressResponse>(
      `/api/v1/teacher/daily-desk/lessons/${encodeURIComponent(lessonId)}`,
      { method: 'PATCH', actor, body: payload }
    ),

  listStudentAttentionSignals: (actor: DemoActor, includeDismissed = false) =>
    requestJson<{ items: StudentAttentionSignalResponse[]; total: number }>(
      `/api/v1/teacher/daily-desk/attention${includeDismissed ? '?include_dismissed=true' : ''}`,
      { actor }
    ),

  actOnAttentionSignal: (
    actor: DemoActor,
    payload: {
      student_profile_id: string;
      classroom_id: string;
      signal_key: string;
      action: 'acknowledged' | 'dismissed' | 'followup_created';
      note?: string;
      followup_title?: string;
      followup_due_date?: string;
    }
  ) =>
    requestJson<{ ack_id: string; signal_key: string; action: string; followup_id: string | null }>(
      '/api/v1/teacher/daily-desk/attention/action',
      { method: 'POST', actor, body: payload }
    ),

  listTeacherNotes: (actor: DemoActor) =>
    requestJson<{ items: TeacherDailyNoteResponse[]; total: number }>(
      '/api/v1/teacher/daily-desk/notes',
      { actor }
    ),

  createTeacherNote: (
    actor: DemoActor,
    payload: {
      content: string;
      category: TeacherDailyNoteResponse['category'];
      note_date?: string;
      classroom_id?: string | null;
    }
  ) =>
    requestJson<TeacherDailyNoteResponse>('/api/v1/teacher/daily-desk/notes', {
      method: 'POST',
      actor,
      body: payload,
    }),

  deleteTeacherNote: async (actor: DemoActor, noteId: string): Promise<void> => {
    const { headers } = await buildHeaders(actor);
    const resp = await fetch(
      `${API_BASE_URL}/api/v1/teacher/daily-desk/notes/${encodeURIComponent(noteId)}`,
      { method: 'DELETE', headers }
    );
    if (!resp.ok) {
      throw await parseErrorResponse(resp);
    }
  },

  listFollowUps: (actor: DemoActor) =>
    requestJson<{ items: TeacherFollowUpResponse[]; total: number }>(
      '/api/v1/teacher/daily-desk/follow-ups',
      { actor }
    ),

  createFollowUp: (
    actor: DemoActor,
    payload: { title: string; details?: string; due_date?: string | null; classroom_id?: string | null }
  ) =>
    requestJson<TeacherFollowUpResponse>('/api/v1/teacher/daily-desk/follow-ups', {
      method: 'POST',
      actor,
      body: payload,
    }),

  updateFollowUp: (
    actor: DemoActor,
    followupId: string,
    payload: { status?: 'open' | 'completed' | 'dismissed'; due_date?: string | null }
  ) =>
    requestJson<{ followup_id: string; status: string; completed_at: string | null }>(
      `/api/v1/teacher/daily-desk/follow-ups/${encodeURIComponent(followupId)}`,
      { method: 'PATCH', actor, body: payload }
    ),

  getAssignmentGuardianNotifications: (actor: DemoActor, assignmentId: string) =>
    requestJson<AssignmentGuardianNotificationsResponse>(
      `/api/v1/teacher/assignments/${encodeURIComponent(assignmentId)}/guardian-notifications`,
      { actor }
    ),

  retryAssignmentGuardianNotifications: (actor: DemoActor, assignmentId: string) =>
    requestJson<RetryGuardianNotificationsResponse>(
      `/api/v1/teacher/assignments/${encodeURIComponent(assignmentId)}/guardian-notifications/retry`,
      { method: 'POST', actor }
    ),

  listAssignmentReminderHistory: (actor: DemoActor, assignmentId?: string) => {
    const qs = assignmentId ? `?assignment_id=${encodeURIComponent(assignmentId)}` : '';
    return requestJson<AssignmentReminderHistoryResponse>(`/api/v1/reminders/history${qs}`, {
      actor,
    });
  },

  // Isolated AI Evaluation Engine
  getTeacherAIEvaluation: (actor: DemoActor, submissionId: string) =>
    requestJson<AIEvaluationBundleResponse>(
      `/api/v1/ai-evaluation/teacher/submissions/${encodeURIComponent(submissionId)}`,
      { actor }
    ),

  submitTeacherAIReview: (
    actor: DemoActor,
    submissionId: string,
    payload: {
      question_overrides: {
        question_id: string;
        approved: boolean;
        rejected: boolean;
        final_marks: number;
        teacher_feedback: string;
        edited_correct_answer?: string | null;
      }[];
      teacher_comments: string;
      review_action: 'save_draft' | 'approve' | 'reject' | 'publish';
    }
  ) =>
    requestJson<AIEvaluationBundleResponse>(
      `/api/v1/ai-evaluation/teacher/submissions/${encodeURIComponent(submissionId)}/review`,
      { method: 'PUT', actor, body: payload }
    ),

  requestAIReevaluation: (
    actor: DemoActor,
    submissionId: string,
    payload?: {
      ocr_corrections?: {
        question_id: string;
        corrected_question_text?: string | null;
        corrected_student_answer: string;
        corrected_working_steps: string[];
        mark_as_unanswered?: boolean;
      }[];
      process_immediately?: boolean;
    }
  ) =>
    requestJson<{
      job: AIEvaluationBundleResponse['job'];
      processed?: boolean;
      bundle?: AIEvaluationBundleResponse | null;
    }>(
      `/api/v1/ai-evaluation/teacher/submissions/${encodeURIComponent(submissionId)}/reevaluate`,
      { method: 'POST', actor, ...(payload ? { body: payload } : {}) }
    ),

  getTeacherClassReport: (actor: DemoActor, assignmentId: string) =>
    requestJson<ClassPerformanceReportResponse>(
      `/api/v1/ai-evaluation/teacher/assignments/${encodeURIComponent(assignmentId)}/class-report`,
      { actor }
    ),

  getStudentApprovedFeedback: (actor: DemoActor, submissionId: string) =>
    requestJson<StudentApprovedFeedbackResponse>(
      `/api/v1/ai-evaluation/student/submissions/${encodeURIComponent(submissionId)}/feedback`,
      { actor }
    ),

  getAdminAIEvaluationHealth: (actor: DemoActor) =>
    requestJson<AdminAIEvaluationHealthResponse>('/api/v1/ai-evaluation/admin/health', {
      actor,
    }),

  previewIndividualStudentReport: (
    actor: DemoActor,
    studentProfileId: string,
    academicYear?: string
  ) => {
    const qs = academicYear ? `?academic_year=${encodeURIComponent(academicYear)}` : '';
    return requestJson<IndividualStudentReportPreview>(
      `/api/v1/students/${encodeURIComponent(studentProfileId)}/academic-report/preview${qs}`,
      { actor }
    );
  },

  async downloadIndividualStudentReportPdf(
    actor: DemoActor,
    studentProfileId: string,
    academicYear?: string
  ): Promise<Blob> {
    const qs = academicYear ? `?academic_year=${encodeURIComponent(academicYear)}` : '';
    const { headers } = await buildHeaders(actor);
    const resp = await fetch(
      `${API_BASE_URL}/api/v1/students/${encodeURIComponent(studentProfileId)}/academic-report/pdf${qs}`,
      { method: 'GET', headers }
    );
    if (!resp.ok) {
      throw await parseErrorResponse(resp);
    }
    return await resp.blob();
  },

  async downloadMyStudentReportPdf(actor: DemoActor, academicYear?: string): Promise<Blob> {
    const qs = academicYear ? `?academic_year=${encodeURIComponent(academicYear)}` : '';
    const { headers } = await buildHeaders(actor);
    const resp = await fetch(`${API_BASE_URL}/api/v1/students/me/academic-report/pdf${qs}`, {
      method: 'GET',
      headers,
    });
    if (!resp.ok) {
      throw await parseErrorResponse(resp);
    }
    return await resp.blob();
  },

  // ---- Guardian Portal & Admin Verification ----
  getGuardianProfile: (actor: DemoActor) =>
    requestJson<{
      guardian_user_id: string;
      full_name: string;
      phone_masked: string | null;
      preferred_language: 'en' | 'ne';
      account_status: 'pending' | 'verified' | 'rejected' | 'suspended';
      created_at: string;
      updated_at: string;
    }>('/api/v1/guardian/profile', { actor }),

  updateGuardianProfile: (
    actor: DemoActor,
    payload: { full_name: string; phone_masked?: string | null; preferred_language: 'en' | 'ne' }
  ) =>
    requestJson<Record<string, unknown>>('/api/v1/guardian/profile', {
      method: 'PUT',
      actor,
      body: payload,
    }),

  createGuardianLinkRequest: (
    actor: DemoActor,
    payload: {
      student_identifier_input: string;
      student_name_input: string;
      relationship_label: string;
      verification_note?: string;
    }
  ) =>
    requestJson<Record<string, unknown>>('/api/v1/guardian/link-requests', {
      method: 'POST',
      actor,
      body: payload,
    }),

  listGuardianLinkRequests: (actor: DemoActor) =>
    requestJson<{
      items: {
        request_id: string;
        student_identifier_input: string;
        student_name_input: string;
        relationship_label: string;
        verification_note: string;
        status: 'pending' | 'verified' | 'rejected' | 'suspended';
        created_at: string;
        reviewed_at: string | null;
        admin_decision_note: string;
      }[];
      total: number;
    }>('/api/v1/guardian/link-requests', { actor }),

  listGuardianVerifiedStudents: (actor: DemoActor) =>
    requestJson<{
      account_status: 'pending' | 'verified' | 'rejected' | 'suspended';
      items: {
        relationship_id: string;
        relationship_label: string;
        student_profile_id: string;
        public_student_id: string | null;
        student_name: string;
        class_name: string | null;
        section: string | null;
        institution: string | null;
      }[];
      total: number;
    }>('/api/v1/guardian/students', { actor }),

  getGuardianStudentDashboard: (actor: DemoActor, studentProfileId: string) =>
    requestJson<{
      student: {
        student_profile_id: string;
        public_student_id: string | null;
        student_name: string;
        class_name: string;
        section: string;
        institution: string;
        academic_year: string;
      };
      attendance: {
        total_days: number;
        present_days: number;
        attendance_percentage: number;
      };
      academic_summary: {
        total_assignments: number;
        completed_assignments: number;
        pending_assignments: number;
        missing_assignments: number;
        published_reports_count: number;
        average_percentage: number | null;
      };
      assignments: {
        assignment_id: string;
        title: string;
        subject: string;
        classroom_name: string;
        due_at: string | null;
        max_marks: number;
        submitted_at: string | null;
        is_late: boolean;
        tracking_state: string;
        evaluation_status: string;
      }[];
      published_feedback: {
        submission_id: string;
        assignment_id: string;
        assignment_title: string;
        subject: string;
        total_marks: number;
        max_marks: number;
        percentage: number;
        teacher_feedback: string;
        strengths: string[];
        improvements: string[];
        question_breakdown: Record<string, unknown>[];
        released_at: string;
      }[];
      notifications: {
        notification_id: string;
        channel: string;
        notification_type: string;
        status: string;
        created_at: string;
      }[];
      announcements: {
        announcement_id: string;
        title: string;
        body: string;
        audience: string;
        created_at: string;
      }[];
    }>(`/api/v1/guardian/students/${encodeURIComponent(studentProfileId)}/dashboard`, { actor }),

  adminListGuardians: (actor: DemoActor) =>
    requestJson<{
      items: {
        guardian_user_id: string;
        full_name: string;
        phone_masked: string | null;
        account_status: 'pending' | 'verified' | 'rejected' | 'suspended';
        verified_students_count: number;
        created_at: string;
      }[];
      total: number;
    }>('/api/v1/admin/guardians', { actor }),

  adminListGuardianRequests: (actor: DemoActor, status?: string) => {
    const qs = status ? `?status=${encodeURIComponent(status)}` : '';
    return requestJson<{
      items: {
        request_id: string;
        guardian_user_id: string;
        guardian_name: string;
        student_profile_id: string | null;
        student_identifier_input: string;
        student_name_input: string;
        relationship_label: string;
        verification_note: string;
        status: 'pending' | 'verified' | 'rejected' | 'suspended';
        created_at: string;
        admin_decision_note: string;
      }[];
      total: number;
    }>(`/api/v1/admin/guardian-requests${qs}`, { actor });
  },

  adminDecideGuardianRequest: (
    actor: DemoActor,
    requestId: string,
    payload: {
      decision: 'pending' | 'verified' | 'rejected' | 'suspended';
      student_profile_id?: string | null;
      decision_note?: string;
    }
  ) =>
    requestJson<Record<string, unknown>>(
      `/api/v1/admin/guardian-requests/${encodeURIComponent(requestId)}/decision`,
      { method: 'POST', actor, body: payload }
    ),

  adminUpdateGuardianStatus: (
    actor: DemoActor,
    guardianUserId: string,
    status: 'pending' | 'verified' | 'rejected' | 'suspended'
  ) =>
    requestJson<Record<string, unknown>>(
      `/api/v1/admin/guardians/${encodeURIComponent(guardianUserId)}/status`,
      { method: 'POST', actor, body: { status } }
    ),

  adminCreateAnnouncement: (
    actor: DemoActor,
    payload: { title: string; body: string; audience?: string }
  ) =>
    requestJson<Record<string, unknown>>('/api/v1/admin/announcements', {
      method: 'POST',
      actor,
      body: payload,
    }),

  // ---- Student Discussions & Moderation ----
  listDiscussionPosts: (
    actor: DemoActor,
    params?: { category?: string; q?: string; sort?: 'recent' | 'popular' }
  ) => {
    const sp = new URLSearchParams();
    if (params?.category) sp.set('category', params.category);
    if (params?.q) sp.set('q', params.q);
    if (params?.sort) sp.set('sort', params.sort);
    const qs = sp.toString() ? `?${sp.toString()}` : '';
    return requestJson<{
      categories: string[];
      items: {
        post_id: string;
        author_display_name: string;
        author_role: string;
        category: string;
        title: string;
        content: string;
        is_pinned: boolean;
        is_hidden: boolean;
        reply_count: number;
        reaction_count: number;
        user_reacted: boolean;
        created_at: string;
      }[];
      total: number;
    }>(`/api/v1/discussions/posts${qs}`, { actor });
  },

  createDiscussionPost: (
    actor: DemoActor,
    payload: {
      category: string;
      title: string;
      content: string;
      author_display_name?: string;
    }
  ) =>
    requestJson<Record<string, unknown>>('/api/v1/discussions/posts', {
      method: 'POST',
      actor,
      body: payload,
    }),

  getDiscussionPost: (actor: DemoActor, postId: string) =>
    requestJson<{
      post_id: string;
      author_display_name: string;
      author_role: string;
      category: string;
      title: string;
      content: string;
      is_pinned: boolean;
      is_hidden: boolean;
      reply_count: number;
      reaction_count: number;
      user_reacted: boolean;
      created_at: string;
      replies: {
        reply_id: string;
        author_display_name: string;
        author_role: string;
        content: string;
        is_pinned: boolean;
        is_hidden: boolean;
        created_at: string;
      }[];
    }>(`/api/v1/discussions/posts/${encodeURIComponent(postId)}`, { actor }),

  replyToDiscussionPost: (
    actor: DemoActor,
    postId: string,
    payload: { content: string; author_display_name?: string }
  ) =>
    requestJson<Record<string, unknown>>(
      `/api/v1/discussions/posts/${encodeURIComponent(postId)}/replies`,
      { method: 'POST', actor, body: payload }
    ),

  toggleDiscussionReaction: (actor: DemoActor, postId: string) =>
    requestJson<{ post_id: string; reacted: boolean; reaction_count: number }>(
      `/api/v1/discussions/posts/${encodeURIComponent(postId)}/reactions`,
      { method: 'POST', actor }
    ),

  reportDiscussionPost: (actor: DemoActor, postId: string, reason: string) =>
    requestJson<Record<string, unknown>>(
      `/api/v1/discussions/posts/${encodeURIComponent(postId)}/report`,
      { method: 'POST', actor, body: { reason } }
    ),

  moderateDiscussionPost: (
    actor: DemoActor,
    postId: string,
    payload: { is_pinned?: boolean; is_hidden?: boolean; hidden_reason?: string }
  ) =>
    requestJson<Record<string, unknown>>(
      `/api/v1/discussions/posts/${encodeURIComponent(postId)}/moderate`,
      { method: 'POST', actor, body: payload }
    ),

  listDiscussionReports: (actor: DemoActor) =>
    requestJson<{
      items: {
        report_id: string;
        post_id: string;
        post_title: string;
        post_category: string;
        post_author: string;
        reason: string;
        status: 'open' | 'resolved' | 'dismissed';
        created_at: string;
      }[];
      total: number;
    }>('/api/v1/discussions/reports', { actor }),

  resolveDiscussionReport: (
    actor: DemoActor,
    reportId: string,
    payload: { status: 'resolved' | 'dismissed'; resolution_note?: string; hide_post?: boolean }
  ) =>
    requestJson<Record<string, unknown>>(
      `/api/v1/discussions/reports/${encodeURIComponent(reportId)}/resolve`,
      { method: 'POST', actor, body: payload }
    ),

  adminSuspendDiscussionUser: (
    actor: DemoActor,
    userId: string,
    payload: { is_suspended: boolean; reason?: string }
  ) =>
    requestJson<Record<string, unknown>>(
      `/api/v1/admin/discussions/users/${encodeURIComponent(userId)}/suspension`,
      { method: 'POST', actor, body: payload }
    ),
};
