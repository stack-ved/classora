import React from 'react';
import { Routes, Route, Outlet } from 'react-router-dom';
import RootLayout from '../layouts/RootLayout';
import TeacherLayout from '../layouts/TeacherLayout';
import StudentLayout from '../layouts/StudentLayout';
import ProtectedRoute from '../components/auth/ProtectedRoute';
import { UdaanDemoProvider } from '../demo/UdaanDemoContext';
import UdaanDemoHomePage from '../pages/demo/UdaanDemoHomePage';
import UdaanTeacherPortal from '../pages/demo/UdaanTeacherPortal';
import UdaanStudentPortal from '../pages/demo/UdaanStudentPortal';
import UdaanGuardianPortal from '../pages/demo/UdaanGuardianPortal';
import UdaanAdminPortal from '../pages/demo/UdaanAdminPortal';
import HomePage from '../pages/HomePage';
import LoginPage from '../pages/auth/LoginPage';
import RegisterPage from '../pages/auth/RegisterPage';
import ForgotPasswordPage from '../pages/auth/ForgotPasswordPage';
import ResetPasswordPage from '../pages/auth/ResetPasswordPage';
import AuthCallbackPage from '../pages/auth/AuthCallbackPage';
import OnboardingPage from '../pages/auth/OnboardingPage';
import GuardianVerificationPendingPage from '../pages/auth/GuardianVerificationPendingPage';
import VerifyGuardianEmailPage from '../pages/auth/VerifyGuardianEmailPage';
import TeacherDashboardPage from '../pages/teacher/TeacherDashboardPage';
import TeacherDailyDeskPage from '../pages/teacher/TeacherDailyDeskPage';
import TeacherClassroomsPage from '../pages/teacher/TeacherClassroomsPage';
import TeacherClassroomDetailPage from '../pages/teacher/TeacherClassroomDetailPage';
import TeacherAssignmentsPage from '../pages/teacher/TeacherAssignmentsPage';
import TeacherAssignmentTrackingPage from '../pages/teacher/TeacherAssignmentTrackingPage';
import TeacherStudentProgressPage from '../pages/teacher/TeacherStudentProgressPage';
import TeacherStudentPortfolioPage from '../pages/teacher/TeacherStudentPortfolioPage';
import TeacherPracticalsPage from '../pages/teacher/TeacherPracticalsPage';
import CreateAssignmentPage from '../pages/teacher/CreateAssignmentPage';
import TeacherReviewQueuePage from '../pages/teacher/TeacherReviewQueuePage';
import TeacherReviewWorkspacePage from '../pages/teacher/TeacherReviewWorkspacePage';
import TeacherAIReviewPage from '../pages/teacher/TeacherAIReviewPage';
import TeacherClassReportPage from '../pages/teacher/TeacherClassReportPage';
import TeacherReleasedResultsPage from '../pages/teacher/TeacherReleasedResultsPage';
import StudentDashboardPage from '../pages/student/StudentDashboardPage';
import StudentAssignmentsPage from '../pages/student/StudentAssignmentsPage';
import StudentSubmitPage from '../pages/student/StudentSubmitPage';
import StudentSubmissionsPage from '../pages/student/StudentSubmissionsPage';
import StudentResultsPage from '../pages/student/StudentResultsPage';
import StudentAIFeedbackPage from '../pages/student/StudentAIFeedbackPage';
import StudentPortfolioPage from '../pages/student/StudentPortfolioPage';
import JoinClassroomPage from '../pages/student/JoinClassroomPage';
import GuardianDashboardPage from '../pages/guardian/GuardianDashboardPage';
import DiscussionsPage from '../pages/discussions/DiscussionsPage';
import AdminDashboardPage from '../pages/admin/AdminDashboardPage';
import NotFoundPage from '../pages/NotFoundPage';

export default function AppRoutes(): React.ReactElement {
  return (
    <Routes>
      {/* Isolated UDAAN Hackathon Interactive Judges Demo (No Login Required) */}
      <Route
        path="/udaan-demo"
        element={
          <UdaanDemoProvider>
            <Outlet />
          </UdaanDemoProvider>
        }
      >
        <Route index element={<UdaanDemoHomePage />} />
        <Route path="teacher" element={<UdaanTeacherPortal />} />
        <Route path="student" element={<UdaanStudentPortal />} />
        <Route path="guardian" element={<UdaanGuardianPortal />} />
        <Route path="admin" element={<UdaanAdminPortal />} />
      </Route>

      {/* Full-viewport Glassmorphism Authentication Routes */}
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route path="/auth/callback" element={<AuthCallbackPage />} />
      <Route path="/onboarding" element={<OnboardingPage />} />
      <Route path="/verify-guardian" element={<VerifyGuardianEmailPage />} />
      <Route
        path="/guardian-verification-pending"
        element={
          <ProtectedRoute>
            <GuardianVerificationPendingPage />
          </ProtectedRoute>
        }
      />

      {/* Main Application Shell & Preserved Workspaces */}
      <Route path="/" element={<RootLayout />}>
        <Route index element={<HomePage />} />

        <Route
          path="join-class"
          element={
            <ProtectedRoute>
              <JoinClassroomPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="join-class/:invitationCode"
          element={
            <ProtectedRoute>
              <JoinClassroomPage />
            </ProtectedRoute>
          }
        />

        <Route
          path="teacher"
          element={
            <ProtectedRoute allowedRoles={['teacher']}>
              <TeacherLayout />
            </ProtectedRoute>
          }
        >
          <Route index element={<TeacherDailyDeskPage />} />
          <Route path="workbench" element={<TeacherDashboardPage />} />
          <Route path="classrooms" element={<TeacherClassroomsPage />} />
          <Route path="classrooms/:classroomId" element={<TeacherClassroomDetailPage />} />
          <Route path="assignments" element={<TeacherAssignmentsPage />} />
          <Route path="assignments/new" element={<CreateAssignmentPage />} />
          <Route path="assignments/:assignmentId/tracking" element={<TeacherAssignmentTrackingPage />} />
          <Route path="assignments/:assignmentId/class-report" element={<TeacherClassReportPage />} />
          <Route path="students/:studentProfileId/progress" element={<TeacherStudentProgressPage />} />
          <Route path="students/:profileId/portfolio" element={<TeacherStudentPortfolioPage />} />
          <Route path="practicals" element={<TeacherPracticalsPage />} />
          <Route path="review-queue" element={<TeacherReviewQueuePage />} />
          <Route path="review/:submissionId" element={<TeacherReviewWorkspacePage />} />
          <Route path="ai-review/:submissionId" element={<TeacherAIReviewPage />} />
          <Route path="released" element={<TeacherReleasedResultsPage />} />
          <Route path="discussions" element={<DiscussionsPage />} />
        </Route>

        <Route
          path="student"
          element={
            <ProtectedRoute allowedRoles={['student']}>
              <StudentLayout />
            </ProtectedRoute>
          }
        >
          <Route index element={<StudentDashboardPage />} />
          <Route path="assignments" element={<StudentAssignmentsPage />} />
          <Route path="assignments/:assignmentId/submit" element={<StudentSubmitPage />} />
          <Route path="submissions" element={<StudentSubmissionsPage />} />
          <Route path="results" element={<StudentResultsPage />} />
          <Route path="feedback/:submissionId" element={<StudentAIFeedbackPage />} />
          <Route path="portfolio" element={<StudentPortfolioPage />} />
          <Route path="discussions" element={<DiscussionsPage />} />
        </Route>

        <Route
          path="guardian"
          element={
            <ProtectedRoute allowedRoles={['guardian']}>
              <GuardianDashboardPage />
            </ProtectedRoute>
          }
        />

        <Route
          path="admin"
          element={
            <ProtectedRoute allowedRoles={['administrator']}>
              <AdminDashboardPage />
            </ProtectedRoute>
          }
        />

        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
