# NyayaMath AI — Frontend

React 18 + Vite 6 + TypeScript frontend for **NyayaMath AI**, connected to the FastAPI backend (`/api/v1`).

## Features (Phase 6 Step 6.1)
- **Centralized API Client (`src/services/apiClient.ts`):** Configurable `VITE_API_BASE_URL`, multipart file upload, authenticated document Blob retrieval, and structured `ApiError` handling.
- **Role-Based Workspaces:**
  - **Teacher (`/teacher`):** Unified Teacher Workbench (6 live KPI cards, Upcoming Deadlines, filterable & sortable Submission Inbox), Classrooms (overview metrics, create/edit, activate/deactivate, copy `/join-class/{code}` link, regenerate code, searchable roster with student progress links), Assignment Submission Tracking (`/teacher/assignments/:assignmentId/tracking` with search, filters, sort & review links), Student Progress History (`/teacher/students/:studentProfileId/progress`), Assignments, Create Assignment (PDF extraction or manual entry), Review Queue, 4-Layer Mathematics Evaluation Workspace (Original Student Work, Extracted OCR Content, Provisional AI Mathematical Analysis, and Teacher Review / Personalized Feedback / Approve / Reopen / Publish), and Released Results.
  - **Student (`/student` & `/join-class/:code`):** Dashboard (permanent NyayaMath Student ID badge, in-app assignment notifications with mark-as-read, joined classrooms, quick join by code), Join Classroom invitation confirmation page, Available Assignments (classroom-scoped), Submit Assignment (questions, `Asia/Kathmandu` deadline, late-submission policy, authorized original PDF viewer, on-time/late confirmation), My Submissions, and Released Results.
- **Development Demo Identity (`src/context/DemoAuthContext.tsx`):** Strictly hidden unless the backend runs in `development` mode with `ENABLE_DEV_IDENTITY_HEADERS=true`. Never replaces production authentication.

## Local Development

1. **Start the Backend (with opt-in dev demo headers for local testing):**
   ```powershell
   $env:ENVIRONMENT="development"
   $env:ENABLE_DEV_IDENTITY_HEADERS="true"
   .\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --port 8000
   ```
2. **Start the Frontend:**
   ```powershell
   npm --prefix frontend run dev
   ```
   Open `http://localhost:5173`. Copy `frontend/.env.example` to `frontend/.env` to customize `VITE_API_BASE_URL`.

## Demo Sequence (Verified in Step 6.2)
1. Start the backend with `ENVIRONMENT=development` and `ENABLE_DEV_IDENTITY_HEADERS=true`, and start the frontend with `npm --prefix frontend run dev`.
2. Open `http://localhost:5173/` and confirm **API Connected** and **Development Demo Mode**.
3. Select **Ms. Sharma (`teacher_1`)** → **Create Assignment** → create a draft algebra assignment with rubric → open it from **Assignments**.
4. Click **Switch Identity** → select **Aarav (`student_1`)** → open **Available Assignments** → upload a PDF, PNG, or JPEG → verify submission appears in **My Submissions** without provisional marks and **Released Results** remains empty.
5. Switch back to **Ms. Sharma (`teacher_1`)** → **Review Queue** → **Open Workspace** → inspect the original uploaded document → **Start Teacher Review** → enter OCR corrections, confirmed marks, and feedback → **Save Confirmed Review** → **Approve Review** → **Release Result to Student**.
6. Switch back to **Aarav (`student_1`)** → **Released Results** → verify confirmed marks, question breakdown, and teacher feedback.

## Known Prototype Limitations
- Real authentication (Supabase Auth / JWTs) is not yet implemented; development demo headers are strictly opt-in for local development and forbidden in production.
- Automated OCR requires a configured `GEMINI_API_KEY` in `backend/.env`; without it, submissions still persist cleanly and route to manual teacher review with the original document intact.
- Local SQLite and local filesystem document storage (`backend/storage/documents`) are used for the hackathon prototype rather than cloud storage.

## Build & Typecheck
```powershell
npm --prefix frontend run typecheck
npm --prefix frontend run build
```
