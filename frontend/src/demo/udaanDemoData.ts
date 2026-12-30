/**
 * Isolated deterministic dataset for the UDAAN Hackathon Judges Demo.
 *
 * STRICT SEPARATION:
 * - Pure client-side TypeScript data. Never touches backend APIs or real DBs.
 * - Never sends real WhatsApp messages or emails.
 * - All identities and records belong to the fictional "Everest Secondary School".
 */

export type DemoSubmissionStatus =
  | 'not_submitted'
  | 'submitted_ai_ready'
  | 'pending_teacher_review'
  | 'published';

export interface DemoQuestionFeedback {
  id: string;
  questionNumber: string;
  prompt: string;
  studentTranscription: string;
  ocrConfidence: 'high' | 'uncertain';
  ocrNote?: string;
  aiSuggestedMarks: number;
  teacherMarks: number;
  maxMarks: number;
  aiObservation: string;
  teacherCorrection: string;
}

export interface DemoSubmission {
  id: string;
  assignmentId: string;
  assignmentTitle: string;
  subject: string;
  studentName: string;
  studentRoll: string;
  submittedAt: string;
  status: DemoSubmissionStatus;
  totalMaxMarks: number;
  aiSuggestedTotal: number;
  teacherFinalTotal: number | null;
  teacherFeedback: string;
  uncertainOcrCount: number;
  publishedAt?: string;
  questions: DemoQuestionFeedback[];
}

export interface DemoAssignment {
  id: string;
  title: string;
  subject: string;
  className: string;
  teacherName: string;
  dueDate: string;
  dueLabel: string;
  maxMarks: number;
  totalStudents: number;
  submittedCount: number;
  reviewedCount: number;
  status: 'active' | 'completed';
  description: string;
}

export interface DemoStudentSummary {
  id: string;
  name: string;
  rollNo: string;
  className: string;
  attendancePercent: number;
  averagePercent: number;
  completedAssignments: number;
  pendingAssignments: number;
  strengths: string;
  focusArea: string;
}

export interface DemoNotification {
  id: string;
  timestamp: string;
  channel: 'Email (Simulated)' | 'WhatsApp (Simulated)' | 'In-App (Demo)';
  recipient: string;
  title: string;
  message: string;
  status: 'Simulated — Not Sent Externally';
}

export interface DemoAnnouncement {
  id: string;
  date: string;
  title: string;
  audience: string;
  body: string;
  author: string;
}

export interface DemoActivityLog {
  id: string;
  timestamp: string;
  actor: string;
  role: 'Teacher' | 'Student' | 'Guardian' | 'Admin' | 'AI Assistant';
  action: string;
  detail: string;
}

export interface DemoDiscussionReply {
  id: string;
  authorName: string;
  authorRole: 'Student' | 'Teacher' | 'Admin';
  content: string;
  isPinned?: boolean;
  createdAt: string;
}

export interface DemoDiscussionPost {
  id: string;
  category:
    | 'Mathematics'
    | 'Science'
    | 'English'
    | 'Computer Science'
    | 'General Questions'
    | 'Assignment Discussion';
  title: string;
  content: string;
  authorName: string;
  authorRole: 'Student' | 'Teacher';
  createdAt: string;
  isPinned?: boolean;
  helpfulCount: number;
  userReacted?: boolean;
  replies: DemoDiscussionReply[];
}

export interface DemoGuardianLinkRequest {
  id: string;
  guardianName: string;
  studentName: string;
  studentId: string;
  relationship: string;
  status: 'pending' | 'verified' | 'rejected';
  requestedAt: string;
}

export interface UdaanDemoState {
  institution: {
    name: string;
    location: string;
    academicYear: string;
    totalTeachers: number;
    totalStudents: number;
    totalGuardians: number;
    totalClasses: number;
    averageAttendance: number;
    averageScore: number;
  };
  profiles: {
    teacher: {
      name: string;
      role: string;
      department: string;
      classes: string[];
      subjects: string[];
      email: string;
    };
    student: {
      name: string;
      studentId: string;
      rollNo: string;
      className: string;
      subjects: string[];
      attendancePercent: number;
      daysPresent: number;
      totalSchoolDays: number;
      guardianName: string;
    };
    guardian: {
      name: string;
      relation: string;
      linkedStudent: string;
      linkedStudentClass: string;
      maskedPhone: string;
      maskedEmail: string;
    };
    admin: {
      name: string;
      office: string;
      institution: string;
    };
  };
  assignments: DemoAssignment[];
  submissions: DemoSubmission[];
  classRoster: DemoStudentSummary[];
  notifications: DemoNotification[];
  announcements: DemoAnnouncement[];
  activityLog: DemoActivityLog[];
  schoolClasses: {
    id: string;
    name: string;
    teacher: string;
    subjects: string;
    students: number;
    completionRate: number;
    avgScore: number;
  }[];
  schoolTeachers: {
    id: string;
    name: string;
    subjects: string;
    classes: string;
    pendingReviews: number;
    status: string;
  }[];
  discussions: DemoDiscussionPost[];
  guardianLinkRequests: DemoGuardianLinkRequest[];
}

export function createInitialUdaanDemoState(): UdaanDemoState {
  return {
    institution: {
      name: 'Everest Secondary School',
      location: 'Kathmandu, Nepal',
      academicYear: '2083 BS (2026–2027)',
      totalTeachers: 28,
      totalStudents: 480,
      totalGuardians: 465,
      totalClasses: 16,
      averageAttendance: 93.6,
      averageScore: 84.5,
    },
    profiles: {
      teacher: {
        name: 'Sita Sharma',
        role: 'Senior Mathematics Teacher',
        department: 'Mathematics & Science Faculty',
        classes: ['Grade 10 - Section A', 'Grade 9 - Section B'],
        subjects: ['Compulsory Mathematics', 'Optional Mathematics'],
        email: 'sita.sharma@demo.everest.edu.np',
      },
      student: {
        name: 'Aarav Thapa',
        studentId: 'ESS-10A-012',
        rollNo: '12',
        className: 'Grade 10 - Section A',
        subjects: ['Compulsory Mathematics', 'Optional Mathematics', 'Science', 'English'],
        attendancePercent: 94.2,
        daysPresent: 81,
        totalSchoolDays: 86,
        guardianName: 'Ramesh Thapa',
      },
      guardian: {
        name: 'Ramesh Thapa',
        relation: 'Father (Verified Demo Guardian)',
        linkedStudent: 'Aarav Thapa',
        linkedStudentClass: 'Grade 10 - Section A (Roll #12)',
        maskedPhone: '+977 9841-XX-XX12 (DEMO)',
        maskedEmail: 'ramesh.t***@demo.everest.edu.np',
      },
      admin: {
        name: 'School Administrator',
        office: "Principal's Academic Office",
        institution: 'Everest Secondary School',
      },
    },
    assignments: [
      {
        id: 'DEMO-ASG-1',
        title: 'Quadratic Equations & Factorization',
        subject: 'Compulsory Mathematics',
        className: 'Grade 10 - Section A',
        teacherName: 'Sita Sharma',
        dueDate: '2026-12-28',
        dueLabel: 'Due 2 days ago',
        maxMarks: 20,
        totalStudents: 32,
        submittedCount: 30,
        reviewedCount: 28,
        status: 'active',
        description:
          'Solve quadratic equations by factorization and quadratic formula. Show every intermediate algebraic step clearly.',
      },
      {
        id: 'DEMO-ASG-2',
        title: 'Trigonometric Ratios & Heights',
        subject: 'Optional Mathematics',
        className: 'Grade 10 - Section A',
        teacherName: 'Sita Sharma',
        dueDate: '2027-01-02',
        dueLabel: 'Due in 3 days',
        maxMarks: 15,
        totalStudents: 32,
        submittedCount: 18,
        reviewedCount: 12,
        status: 'active',
        description:
          'Calculate angles of elevation and depression for real-world Nepali landmark word problems using tan, sin, and cos.',
      },
      {
        id: 'DEMO-ASG-3',
        title: 'Linear Equations & Graphing',
        subject: 'Compulsory Mathematics',
        className: 'Grade 10 - Section A',
        teacherName: 'Sita Sharma',
        dueDate: '2026-12-20',
        dueLabel: 'Completed 10 days ago',
        maxMarks: 20,
        totalStudents: 32,
        submittedCount: 32,
        reviewedCount: 32,
        status: 'completed',
        description:
          'Solve simultaneous linear equations graphically and by elimination method.',
      },
      {
        id: 'DEMO-ASG-4',
        title: 'Geometry: Circle Theorems',
        subject: 'Compulsory Mathematics',
        className: 'Grade 10 - Section A',
        teacherName: 'Sita Sharma',
        dueDate: '2027-01-05',
        dueLabel: 'Due in 6 days',
        maxMarks: 20,
        totalStudents: 32,
        submittedCount: 6,
        reviewedCount: 2,
        status: 'active',
        description:
          'Prove central angle and inscribed angle relationships with neat diagrams and reasons.',
      },
    ],
    submissions: [
      {
        id: 'DEMO-SUB-101',
        assignmentId: 'DEMO-ASG-1',
        assignmentTitle: 'Quadratic Equations & Factorization',
        subject: 'Compulsory Mathematics',
        studentName: 'Aarav Thapa',
        studentRoll: '12',
        submittedAt: '2026-12-28 16:40 NPT',
        status: 'pending_teacher_review',
        totalMaxMarks: 20,
        aiSuggestedTotal: 17,
        teacherFinalTotal: null,
        teacherFeedback:
          'Strong factorization work on Q1 and Q3. Review the sign change when moving terms in Q2.',
        uncertainOcrCount: 1,
        questions: [
          {
            id: 'q1',
            questionNumber: 'Q1',
            prompt: 'Solve x² - 5x + 6 = 0 by factorization.',
            studentTranscription: 'x² - 3x - 2x + 6 = 0 -> (x - 3)(x - 2) = 0 -> x = 3, 2',
            ocrConfidence: 'high',
            aiSuggestedMarks: 6,
            teacherMarks: 6,
            maxMarks: 6,
            aiObservation: 'All algebraic transitions verified. Both roots are correct.',
            teacherCorrection: 'Clean, well-structured factorization steps.',
          },
          {
            id: 'q2',
            questionNumber: 'Q2',
            prompt: 'Solve 2x² + 3x - 5 = 0 using the quadratic formula.',
            studentTranscription: 'x = (-3 ± √(9 + 40)) / 4 -> x = (-3 ± 7) / 4 -> x = 1, -5/2 (handwritten minus sign faint)',
            ocrConfidence: 'uncertain',
            ocrNote: 'Uncertain OCR: minus sign before 5/2 was lightly written on scanned page.',
            aiSuggestedMarks: 5,
            teacherMarks: 6,
            maxMarks: 7,
            aiObservation: 'Discriminant (49) is right, but final sign on second root needs teacher visual check.',
            teacherCorrection: 'Confirmed negative sign on handwritten sheet. Minor notation deduction only.',
          },
          {
            id: 'q3',
            questionNumber: 'Q3',
            prompt: 'Find the nature of roots for x² - 4x + 4 = 0.',
            studentTranscription: 'D = (-4)² - 4(1)(4) = 16 - 16 = 0. Roots are real and equal.',
            ocrConfidence: 'high',
            aiSuggestedMarks: 6,
            teacherMarks: 6,
            maxMarks: 7,
            aiObservation: 'Correct discriminant and conclusion; could also state the repeated root x = 2.',
            teacherCorrection: 'Great reasoning! Remember to also write the root value (x = 2) for full marks.',
          },
        ],
      },
      {
        id: 'DEMO-SUB-102',
        assignmentId: 'DEMO-ASG-3',
        assignmentTitle: 'Linear Equations & Graphing',
        subject: 'Compulsory Mathematics',
        studentName: 'Aarav Thapa',
        studentRoll: '12',
        submittedAt: '2026-12-19 18:10 NPT',
        status: 'published',
        totalMaxMarks: 20,
        aiSuggestedTotal: 18,
        teacherFinalTotal: 18,
        teacherFeedback:
          'Excellent graphical work, Aarav! Your axis scaling is neat and accurate. Double-check units on word problems.',
        uncertainOcrCount: 0,
        publishedAt: '2026-12-21 10:15 NPT',
        questions: [
          {
            id: 'q3-1',
            questionNumber: 'Q1',
            prompt: 'Solve 2x + y = 7 and x - y = 2 by elimination.',
            studentTranscription: '3x = 9 -> x = 3, y = 1',
            ocrConfidence: 'high',
            aiSuggestedMarks: 10,
            teacherMarks: 10,
            maxMarks: 10,
            aiObservation: 'Exact solution verified.',
            teacherCorrection: 'Full marks. Clear elimination step.',
          },
          {
            id: 'q3-2',
            questionNumber: 'Q2',
            prompt: 'Plot y = 2x - 1 and identify the y-intercept.',
            studentTranscription: 'Table of values plotted; y-intercept = (0, -1).',
            ocrConfidence: 'high',
            aiSuggestedMarks: 8,
            teacherMarks: 8,
            maxMarks: 10,
            aiObservation: 'Graph and intercept correct; axis labels partially omitted.',
            teacherCorrection: 'Remember to label x and y axes clearly.',
          },
        ],
      },
      {
        id: 'DEMO-SUB-103',
        assignmentId: 'DEMO-ASG-1',
        assignmentTitle: 'Quadratic Equations & Factorization',
        subject: 'Compulsory Mathematics',
        studentName: 'Prisha Gurung',
        studentRoll: '07',
        submittedAt: '2026-12-28 17:05 NPT',
        status: 'pending_teacher_review',
        totalMaxMarks: 20,
        aiSuggestedTotal: 19,
        teacherFinalTotal: null,
        teacherFeedback: 'Very thorough work across all three questions.',
        uncertainOcrCount: 0,
        questions: [
          {
            id: 'pg-q1',
            questionNumber: 'Q1',
            prompt: 'Solve x² - 5x + 6 = 0 by factorization.',
            studentTranscription: '(x - 2)(x - 3) = 0 -> x = 2, 3',
            ocrConfidence: 'high',
            aiSuggestedMarks: 6,
            teacherMarks: 6,
            maxMarks: 6,
            aiObservation: 'Correct factorization and roots.',
            teacherCorrection: 'Well done.',
          },
          {
            id: 'pg-q2',
            questionNumber: 'Q2',
            prompt: 'Solve 2x² + 3x - 5 = 0 using the quadratic formula.',
            studentTranscription: 'x = (-3 ± 7) / 4 -> x = 1 or x = -5/2',
            ocrConfidence: 'high',
            aiSuggestedMarks: 7,
            teacherMarks: 7,
            maxMarks: 7,
            aiObservation: 'Complete and accurate.',
            teacherCorrection: 'Full marks.',
          },
          {
            id: 'pg-q3',
            questionNumber: 'Q3',
            prompt: 'Find the nature of roots for x² - 4x + 4 = 0.',
            studentTranscription: 'D = 0, real and equal roots.',
            ocrConfidence: 'high',
            aiSuggestedMarks: 6,
            teacherMarks: 6,
            maxMarks: 7,
            aiObservation: 'Correct conclusion.',
            teacherCorrection: 'State x = 2 to complete the answer.',
          },
        ],
      },
    ],
    classRoster: [
      {
        id: 'st-1',
        name: 'Aarav Thapa',
        rollNo: '12',
        className: 'Grade 10 - Section A',
        attendancePercent: 94.2,
        averagePercent: 90,
        completedAssignments: 2,
        pendingAssignments: 2,
        strengths: 'Algebraic factorization, graphical interpretation',
        focusArea: 'Showing final verification step & axis labels',
      },
      {
        id: 'st-2',
        name: 'Prisha Gurung',
        rollNo: '07',
        className: 'Grade 10 - Section A',
        attendancePercent: 97.5,
        averagePercent: 94,
        completedAssignments: 3,
        pendingAssignments: 1,
        strengths: 'Quadratic formula & neat presentation',
        focusArea: 'Geometry theorem proofs',
      },
      {
        id: 'st-3',
        name: 'Rohan Adhikari',
        rollNo: '19',
        className: 'Grade 10 - Section A',
        attendancePercent: 88.4,
        averagePercent: 78,
        completedAssignments: 2,
        pendingAssignments: 2,
        strengths: 'Numerical calculation speed',
        focusArea: 'Sign errors in negative roots',
      },
      {
        id: 'st-4',
        name: 'Nisha Karki',
        rollNo: '04',
        className: 'Grade 10 - Section A',
        attendancePercent: 95.0,
        averagePercent: 86,
        completedAssignments: 3,
        pendingAssignments: 1,
        strengths: 'Trigonometry diagrams',
        focusArea: 'Word-problem setup',
      },
    ],
    notifications: [
      {
        id: 'DEMO-NOTIF-1',
        timestamp: '2026-12-28 09:00 NPT',
        channel: 'WhatsApp (Simulated)',
        recipient: 'Ramesh Thapa (+977 9841-XX-XX12)',
        title: 'Assignment Reminder: Trigonometric Ratios & Heights',
        message:
          'Reminder: Aarav Thapa has an upcoming Optional Mathematics assignment due in 3 days (2027-01-02).',
        status: 'Simulated — Not Sent Externally',
      },
      {
        id: 'DEMO-NOTIF-2',
        timestamp: '2026-12-21 10:16 NPT',
        channel: 'Email (Simulated)',
        recipient: 'Ramesh Thapa (ramesh.t***@demo.everest.edu.np)',
        title: 'Published Feedback: Linear Equations & Graphing',
        message:
          'Sita Sharma published Aarav Thapa’s result for Linear Equations & Graphing: 18/20 (90%).',
        status: 'Simulated — Not Sent Externally',
      },
    ],
    announcements: [
      {
        id: 'DEMO-ANN-1',
        date: '2026-12-29',
        title: 'Second Terminal Mathematics Revision Week',
        audience: 'All Grade 10 Students & Guardians',
        body: 'Extra practice worksheets for Quadratic Equations and Circle Theorems are now open in Classora. Parents can track completion from the Guardian Portal.',
        author: 'School Administrator',
      },
      {
        id: 'DEMO-ANN-2',
        date: '2026-12-24',
        title: 'Parent–Teacher Academic Progress Briefing',
        audience: 'Everest Secondary School Guardians',
        body: 'Monthly progress summaries compiled from teacher-approved marks will be shared next Friday at 11:00 AM.',
        author: 'School Administrator',
      },
    ],
    activityLog: [
      {
        id: 'ACT-1',
        timestamp: '2026-12-28 16:42 NPT',
        actor: 'AI Assistant',
        role: 'AI Assistant',
        action: 'Completed provisional check',
        detail: 'Flagged 1 uncertain OCR sign on Aarav Thapa’s Q2 for Sita Sharma’s review.',
      },
      {
        id: 'ACT-2',
        timestamp: '2026-12-28 16:40 NPT',
        actor: 'Aarav Thapa',
        role: 'Student',
        action: 'Submitted assignment',
        detail: 'Uploaded Quadratic Equations & Factorization (3 pages).',
      },
      {
        id: 'ACT-3',
        timestamp: '2026-12-21 10:15 NPT',
        actor: 'Sita Sharma',
        role: 'Teacher',
        action: 'Published feedback',
        detail: 'Approved & released Linear Equations & Graphing marks (18/20) to Aarav Thapa and Ramesh Thapa.',
      },
    ],
    schoolClasses: [
      {
        id: 'cls-10a',
        name: 'Grade 10 - Section A',
        teacher: 'Sita Sharma',
        subjects: 'Compulsory Math, Optional Math',
        students: 32,
        completionRate: 91,
        avgScore: 87,
      },
      {
        id: 'cls-10b',
        name: 'Grade 10 - Section B',
        teacher: 'Bikram Joshi',
        subjects: 'Science, Mathematics',
        students: 30,
        completionRate: 86,
        avgScore: 82,
      },
      {
        id: 'cls-9a',
        name: 'Grade 9 - Section A',
        teacher: 'Anjali Poudel',
        subjects: 'English, Social Studies',
        students: 31,
        completionRate: 89,
        avgScore: 85,
      },
      {
        id: 'cls-9b',
        name: 'Grade 9 - Section B',
        teacher: 'Sita Sharma',
        subjects: 'Compulsory Mathematics',
        students: 29,
        completionRate: 88,
        avgScore: 84,
      },
    ],
    schoolTeachers: [
      {
        id: 't-1',
        name: 'Sita Sharma',
        subjects: 'Compulsory Math, Optional Math',
        classes: 'Grade 10-A, Grade 9-B',
        pendingReviews: 2,
        status: 'Active',
      },
      {
        id: 't-2',
        name: 'Bikram Joshi',
        subjects: 'Science, Physics',
        classes: 'Grade 10-B, Grade 9-A',
        pendingReviews: 4,
        status: 'Active',
      },
      {
        id: 't-3',
        name: 'Anjali Poudel',
        subjects: 'English Literature',
        classes: 'Grade 9-A, Grade 8-A',
        pendingReviews: 1,
        status: 'Active',
      },
    ],
    discussions: [
      {
        id: 'DEMO-POST-1',
        category: 'Mathematics',
        title: 'How do we check if a quadratic equation has equal roots?',
        content:
          'In Q3 of our Quadratic Equations homework, is checking D = b² - 4ac = 0 enough, or should we also find x?',
        authorName: 'Aarav Thapa',
        authorRole: 'Student',
        createdAt: '2026-12-28',
        isPinned: true,
        helpfulCount: 6,
        userReacted: false,
        replies: [
          {
            id: 'DEMO-REP-1',
            authorName: 'Sita Sharma',
            authorRole: 'Teacher',
            content:
              'Great question, Aarav! Proving D = 0 shows the roots are real and equal, and writing the repeated root x = -b / (2a) earns full marks.',
            isPinned: true,
            createdAt: '2026-12-28',
          },
        ],
      },
      {
        id: 'DEMO-POST-2',
        category: 'Assignment Discussion',
        title: 'Trigonometric Ratios — angle of elevation diagram tip',
        content: 'Remember to draw the horizontal line of sight first before marking 30°!',
        authorName: 'Prisha Gurung',
        authorRole: 'Student',
        createdAt: '2026-12-29',
        helpfulCount: 4,
        userReacted: false,
        replies: [],
      },
    ],
    guardianLinkRequests: [
      {
        id: 'DEMO-GREQ-1',
        guardianName: 'Ramesh Thapa',
        studentName: 'Aarav Thapa',
        studentId: 'ESS-10A-012',
        relationship: 'Father',
        status: 'verified',
        requestedAt: '2026-12-15',
      },
      {
        id: 'DEMO-GREQ-2',
        guardianName: 'Maya Gurung',
        studentName: 'Prisha Gurung',
        studentId: 'ESS-10A-007',
        relationship: 'Mother',
        status: 'pending',
        requestedAt: '2026-12-29',
      },
    ],
  };
}
