import React, { createContext, useCallback, useContext, useMemo, useState } from 'react';
import {
  createInitialUdaanDemoState,
  type DemoAssignment,
  type DemoSubmission,
  type UdaanDemoState,
} from './udaanDemoData';

interface UdaanDemoContextValue {
  state: UdaanDemoState;
  toast: string | null;
  clearToast: () => void;
  showToast: (msg: string) => void;
  resetDemo: () => void;
  createDemoAssignment: (input: {
    title: string;
    subject: string;
    dueDate: string;
    maxMarks: number;
    description: string;
  }) => DemoAssignment;
  submitDemoWork: (assignmentId: string, notes: string) => DemoSubmission | null;
  updateDemoQuestionReview: (
    submissionId: string,
    questionId: string,
    updates: { teacherMarks: number; teacherCorrection: string; confirmOcr?: boolean }
  ) => void;
  publishDemoFeedback: (submissionId: string, teacherFeedback: string) => void;
  postDemoAnnouncement: (title: string, audience: string, body: string) => void;
  createDemoDiscussion: (category: string, title: string, content: string) => void;
  replyDemoDiscussion: (postId: string, content: string, authorName?: string, authorRole?: 'Student' | 'Teacher') => void;
  toggleDemoDiscussionHelpful: (postId: string) => void;
  decideDemoGuardianRequest: (requestId: string, decision: 'verified' | 'rejected') => void;
}

const UdaanDemoContext = createContext<UdaanDemoContextValue | null>(null);

export function UdaanDemoProvider({
  children,
}: {
  children: React.ReactNode;
}): React.ReactElement {
  const [state, setState] = useState<UdaanDemoState>(() => createInitialUdaanDemoState());
  const [toast, setToast] = useState<string | null>(null);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
  }, []);

  const clearToast = useCallback(() => {
    setToast(null);
  }, []);

  const resetDemo = useCallback(() => {
    setState(createInitialUdaanDemoState());
    setToast('Demo data reset to initial Everest Secondary School snapshot.');
  }, []);

  const createDemoAssignment = useCallback(
    (input: {
      title: string;
      subject: string;
      dueDate: string;
      maxMarks: number;
      description: string;
    }): DemoAssignment => {
      const newAsg: DemoAssignment = {
        id: `DEMO-ASG-${Date.now().toString().slice(-4)}`,
        title: input.title.trim(),
        subject: input.subject.trim() || 'Compulsory Mathematics',
        className: 'Grade 10 - Section A',
        teacherName: 'Sita Sharma',
        dueDate: input.dueDate || '2027-01-08',
        dueLabel: `Due ${input.dueDate || '2027-01-08'}`,
        maxMarks: input.maxMarks || 20,
        totalStudents: 32,
        submittedCount: 0,
        reviewedCount: 0,
        status: 'active',
        description: input.description.trim() || 'Show complete step-by-step working.',
      };

      setState((prev) => ({
        ...prev,
        assignments: [newAsg, ...prev.assignments],
        notifications: [
          {
            id: `DEMO-NOTIF-${Date.now()}`,
            timestamp: 'Just now (DEMO)',
            channel: 'WhatsApp (Simulated)',
            recipient: `${prev.profiles.guardian.name} (${prev.profiles.guardian.maskedPhone})`,
            title: `New Assignment: ${newAsg.title}`,
            message: `Sita Sharma posted "${newAsg.title}" (${newAsg.subject}) for Grade 10-A. Due: ${newAsg.dueDate}.`,
            status: 'Simulated — Not Sent Externally',
          },
          ...prev.notifications,
        ],
        activityLog: [
          {
            id: `ACT-${Date.now()}`,
            timestamp: 'Just now',
            actor: 'Sita Sharma',
            role: 'Teacher',
            action: 'Created demo assignment',
            detail: `Published "${newAsg.title}" (${newAsg.maxMarks} marks) for Grade 10-A.`,
          },
          ...prev.activityLog,
        ],
      }));

      showToast(
        `DEMO: Assignment "${newAsg.title}" created & simulated guardian alert logged (no real message sent).`
      );
      return newAsg;
    },
    [showToast]
  );

  const submitDemoWork = useCallback(
    (assignmentId: string, notes: string): DemoSubmission | null => {
      let created: DemoSubmission | null = null;

      setState((prev) => {
        const asg = prev.assignments.find((a) => a.id === assignmentId);
        if (!asg) return prev;
        const already = prev.submissions.find(
          (s) => s.assignmentId === assignmentId && s.studentName === prev.profiles.student.name
        );
        if (already) return prev;

        const maxQ1 = Math.ceil(asg.maxMarks * 0.5);
        const maxQ2 = asg.maxMarks - maxQ1;
        const sugQ1 = Math.max(1, maxQ1 - 1);
        const sugQ2 = maxQ2;

        created = {
          id: `DEMO-SUB-${Date.now().toString().slice(-4)}`,
          assignmentId: asg.id,
          assignmentTitle: asg.title,
          subject: asg.subject,
          studentName: prev.profiles.student.name,
          studentRoll: prev.profiles.student.rollNo,
          submittedAt: 'Just now (DEMO)',
          status: 'pending_teacher_review',
          totalMaxMarks: asg.maxMarks,
          aiSuggestedTotal: sugQ1 + sugQ2,
          teacherFinalTotal: null,
          teacherFeedback: 'AI check complete — waiting for Sita Sharma to review and publish.',
          uncertainOcrCount: 1,
          questions: [
            {
              id: `${assignmentId}-q1`,
              questionNumber: 'Q1',
              prompt: `Core problem from ${asg.title}`,
              studentTranscription:
                notes.trim() ||
                'Step 1: Set up trigonometric ratio tan(30°) = h / 20 -> h = 20 / √3 ≈ 11.55 m.',
              ocrConfidence: 'high',
              aiSuggestedMarks: sugQ1,
              teacherMarks: sugQ1,
              maxMarks: maxQ1,
              aiObservation: 'Formula setup and final numerical answer are accurate.',
              teacherCorrection: 'Good working — remember to show rationalized denominator.',
            },
            {
              id: `${assignmentId}-q2`,
              questionNumber: 'Q2',
              prompt: `Application step from ${asg.title}`,
              studentTranscription: 'Diagram labeled with 30° angle of elevation; height rounded to 2 d.p.',
              ocrConfidence: 'uncertain',
              ocrNote: 'Uncertain OCR: handwritten degree symbol faintly scanned — teacher check recommended.',
              aiSuggestedMarks: sugQ2,
              teacherMarks: sugQ2,
              maxMarks: maxQ2,
              aiObservation: 'Logic looks sound; teacher visual verification requested.',
              teacherCorrection: 'Verified handwritten diagram — clear and accurate.',
            },
          ],
        };

        return {
          ...prev,
          assignments: prev.assignments.map((a) =>
            a.id === assignmentId ? { ...a, submittedCount: Math.min(a.totalStudents, a.submittedCount + 1) } : a
          ),
          submissions: [created, ...prev.submissions],
          activityLog: [
            {
              id: `ACT-${Date.now() + 1}`,
              timestamp: 'Just now',
              actor: 'AI Assistant',
              role: 'AI Assistant',
              action: 'Prepared AI-assisted check',
              detail: `Suggested ${sugQ1 + sugQ2}/${asg.maxMarks} for Aarav Thapa’s "${asg.title}" (awaiting teacher approval).`,
            },
            {
              id: `ACT-${Date.now()}`,
              timestamp: 'Just now',
              actor: 'Aarav Thapa',
              role: 'Student',
              action: 'Submitted sample work',
              detail: `Submitted "${asg.title}" in Demo Student Portal.`,
            },
            ...prev.activityLog,
          ],
        };
      });

      showToast(
        'DEMO: Sample work submitted! AI evaluation is now ready in the Teacher Portal for Sita Sharma to review.'
      );
      return created;
    },
    [showToast]
  );

  const updateDemoQuestionReview = useCallback(
    (
      submissionId: string,
      questionId: string,
      updates: { teacherMarks: number; teacherCorrection: string; confirmOcr?: boolean }
    ) => {
      setState((prev) => ({
        ...prev,
        submissions: prev.submissions.map((sub) => {
          if (sub.id !== submissionId) return sub;
          const nextQuestions = sub.questions.map((q) => {
            if (q.id !== questionId) return q;
            const boundedMarks = Math.max(0, Math.min(q.maxMarks, updates.teacherMarks));
            return {
              ...q,
              teacherMarks: boundedMarks,
              teacherCorrection: updates.teacherCorrection,
              ocrConfidence: updates.confirmOcr ? 'high' : q.ocrConfidence,
              ocrNote: updates.confirmOcr ? undefined : q.ocrNote,
            };
          });
          return {
            ...sub,
            questions: nextQuestions,
            uncertainOcrCount: nextQuestions.filter((q) => q.ocrConfidence === 'uncertain').length,
          };
        }),
      }));
    },
    []
  );

  const publishDemoFeedback = useCallback(
    (submissionId: string, teacherFeedback: string) => {
      let publishedTitle = '';
      let finalScoreText = '';

      setState((prev) => {
        const target = prev.submissions.find((s) => s.id === submissionId);
        if (!target) return prev;
        const computedTotal = target.questions.reduce((acc, q) => acc + q.teacherMarks, 0);
        publishedTitle = target.assignmentTitle;
        finalScoreText = `${computedTotal}/${target.totalMaxMarks}`;
        const wasAlreadyPublished = target.status === 'published';

        const nextSubmissions = prev.submissions.map((sub) =>
          sub.id === submissionId
            ? {
                ...sub,
                status: 'published' as const,
                teacherFinalTotal: computedTotal,
                teacherFeedback: teacherFeedback.trim() || sub.teacherFeedback,
                publishedAt: 'Just now (DEMO)',
              }
            : sub
        );

        const nextAssignments = wasAlreadyPublished
          ? prev.assignments
          : prev.assignments.map((a) =>
              a.id === target.assignmentId
                ? { ...a, reviewedCount: Math.min(a.submittedCount, a.reviewedCount + 1) }
                : a
            );

        const isAarav = target.studentName === prev.profiles.student.name;
        const nextNotifications = isAarav
          ? [
              {
                id: `DEMO-NOTIF-${Date.now()}`,
                timestamp: 'Just now (DEMO)',
                channel: 'Email (Simulated)' as const,
                recipient: `${prev.profiles.guardian.name} (${prev.profiles.guardian.maskedEmail})`,
                title: `Published Feedback: ${target.assignmentTitle}`,
                message: `Sita Sharma approved & published ${target.studentName}'s result: ${finalScoreText}. Comment: "${teacherFeedback.trim() || target.teacherFeedback}"`,
                status: 'Simulated — Not Sent Externally' as const,
              },
              ...prev.notifications,
            ]
          : prev.notifications;

        return {
          ...prev,
          assignments: nextAssignments,
          submissions: nextSubmissions,
          notifications: nextNotifications,
          activityLog: [
            {
              id: `ACT-${Date.now()}`,
              timestamp: 'Just now',
              actor: 'Sita Sharma',
              role: 'Teacher',
              action: 'Approved & published feedback',
              detail: `Released ${target.studentName}'s "${target.assignmentTitle}" (${finalScoreText}) to Student & Guardian Portals.`,
            },
            ...prev.activityLog,
          ],
        };
      });

      showToast(
        `DEMO: Published "${publishedTitle}" (${finalScoreText}). Now visible in Student & Guardian Portals (simulated notification logged).`
      );
    },
    [showToast]
  );

  const postDemoAnnouncement = useCallback(
    (title: string, audience: string, body: string) => {
      const cleanTitle = title.trim();
      const cleanBody = body.trim();
      if (!cleanTitle || !cleanBody) return;

      setState((prev) => ({
        ...prev,
        announcements: [
          {
            id: `DEMO-ANN-${Date.now()}`,
            date: 'Today (DEMO)',
            title: cleanTitle,
            audience: audience.trim() || 'All Students & Guardians',
            body: cleanBody,
            author: 'School Administrator',
          },
          ...prev.announcements,
        ],
        activityLog: [
          {
            id: `ACT-${Date.now()}`,
            timestamp: 'Just now',
            actor: 'School Administrator',
            role: 'Admin',
            action: 'Posted school announcement',
            detail: `"${cleanTitle}" shared with ${audience.trim() || 'All Students & Guardians'}.`,
          },
          ...prev.activityLog,
        ],
      }));

      showToast(`DEMO: Announcement "${cleanTitle}" published to Guardian Portal.`);
    },
    [showToast]
  );

  const createDemoDiscussion = useCallback(
    (category: string, title: string, content: string) => {
      const cleanTitle = title.trim();
      const cleanContent = content.trim();
      if (!cleanTitle || !cleanContent) return;
      setState((prev) => ({
        ...prev,
        discussions: [
          {
            id: `DEMO-POST-${Date.now()}`,
            category: category as UdaanDemoState['discussions'][number]['category'],
            title: cleanTitle,
            content: cleanContent,
            authorName: prev.profiles.student.name,
            authorRole: 'Student',
            createdAt: 'Just now (DEMO)',
            helpfulCount: 0,
            userReacted: false,
            replies: [],
          },
          ...prev.discussions,
        ],
        activityLog: [
          {
            id: `ACT-${Date.now()}`,
            timestamp: 'Just now',
            actor: prev.profiles.student.name,
            role: 'Student',
            action: 'Created discussion post',
            detail: `Posted "${cleanTitle}" in ${category}.`,
          },
          ...prev.activityLog,
        ],
      }));
      showToast(`DEMO: Discussion "${cleanTitle}" posted in ${category}.`);
    },
    [showToast]
  );

  const replyDemoDiscussion = useCallback(
    (
      postId: string,
      content: string,
      authorName = 'Aarav Thapa',
      authorRole: 'Student' | 'Teacher' = 'Student'
    ) => {
      const clean = content.trim();
      if (!clean) return;
      setState((prev) => ({
        ...prev,
        discussions: prev.discussions.map((p) =>
          p.id === postId
            ? {
                ...p,
                replies: [
                  ...p.replies,
                  {
                    id: `DEMO-REP-${Date.now()}`,
                    authorName,
                    authorRole,
                    content: clean,
                    createdAt: 'Just now (DEMO)',
                  },
                ],
              }
            : p
        ),
      }));
      showToast('DEMO: Reply added to discussion thread.');
    },
    [showToast]
  );

  const toggleDemoDiscussionHelpful = useCallback((postId: string) => {
    setState((prev) => ({
      ...prev,
      discussions: prev.discussions.map((p) =>
        p.id === postId
          ? {
              ...p,
              userReacted: !p.userReacted,
              helpfulCount: p.userReacted ? Math.max(0, p.helpfulCount - 1) : p.helpfulCount + 1,
            }
          : p
      ),
    }));
  }, []);

  const decideDemoGuardianRequest = useCallback(
    (requestId: string, decision: 'verified' | 'rejected') => {
      setState((prev) => ({
        ...prev,
        guardianLinkRequests: prev.guardianLinkRequests.map((r) =>
          r.id === requestId ? { ...r, status: decision } : r
        ),
        activityLog: [
          {
            id: `ACT-${Date.now()}`,
            timestamp: 'Just now',
            actor: 'School Administrator',
            role: 'Admin',
            action: `Guardian link ${decision}`,
            detail: `Marked guardian linking request ${requestId} as ${decision} (DEMO).`,
          },
          ...prev.activityLog,
        ],
      }));
      showToast(`DEMO: Guardian linking request marked as ${decision}.`);
    },
    [showToast]
  );

  const value = useMemo<UdaanDemoContextValue>(
    () => ({
      state,
      toast,
      clearToast,
      showToast,
      resetDemo,
      createDemoAssignment,
      submitDemoWork,
      updateDemoQuestionReview,
      publishDemoFeedback,
      postDemoAnnouncement,
      createDemoDiscussion,
      replyDemoDiscussion,
      toggleDemoDiscussionHelpful,
      decideDemoGuardianRequest,
    }),
    [
      state,
      toast,
      clearToast,
      showToast,
      resetDemo,
      createDemoAssignment,
      submitDemoWork,
      updateDemoQuestionReview,
      publishDemoFeedback,
      postDemoAnnouncement,
      createDemoDiscussion,
      replyDemoDiscussion,
      toggleDemoDiscussionHelpful,
      decideDemoGuardianRequest,
    ]
  );

  return <UdaanDemoContext.Provider value={value}>{children}</UdaanDemoContext.Provider>;
}

export function useUdaanDemo(): UdaanDemoContextValue {
  const ctx = useContext(UdaanDemoContext);
  if (!ctx) {
    throw new Error('useUdaanDemo must be used within UdaanDemoProvider');
  }
  return ctx;
}
