
<div align="center">

# 🎓 CLASSORA

### A Smarter Way to Teach. A Better Way to Learn.

**Connecting Teachers, Students and Guardians in One Learning Ecosystem.**

<br/>

[![Live Website](https://img.shields.io/badge/🌐_Live_Website-Visit_Classora-2563EB?style=for-the-badge)](https://YOUR-CLASSORA-VERCEL-URL)
[![GitHub](https://img.shields.io/badge/GitHub-Repository-181717?style=for-the-badge&logo=github)](https://github.com/stack-ved/classora)

![React](https://img.shields.io/badge/React-19-61DAFB?style=flat-square&logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white)
![Python](https://img.shields.io/badge/Python-FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-Database-3FCF8E?style=flat-square&logo=supabase&logoColor=white)
![AI](https://img.shields.io/badge/AI-Assisted_Learning-8B5CF6?style=flat-square)

</div>

---

## 🌍 About Classora

Classora is an educational management and learning collaboration platform designed to improve the connection between teachers, students, guardians and schools.

Traditional education often depends on classroom interaction, manual assignment checking and repeated communication between teachers and parents.

Classora brings these activities together in one digital learning environment.

It helps teachers manage assignments, supports AI-assisted evaluation, encourages student discussions, tracks academic progress and allows verified guardians to follow their children's learning journey.

> **Our vision:** Learning should not stop when the school bell rings.

---

## 🚀 Explore Classora

<div align="center">

### Experience the Platform

**[🌐 OPEN CLASSORA LIVE](https://YOUR-CLASSORA-VERCEL-URL)**

Explore the platform and experience its learning ecosystem.

</div>

---

## ✨ Core Features

### 👨‍🏫 1. Teacher Portal

- Create and manage assignments.
- Reuse assignments and learning materials.
- Track lesson and syllabus completion.
- Review student submissions.
- Get AI-assisted evaluation and feedback suggestions.
- Correct and approve feedback before publishing.
- Monitor class and topic-wise progress.

### 🎓 2. Student Portal

- View assignments and deadlines.
- Upload assignment work.
- Track submission and evaluation status.
- Receive teacher-approved feedback.
- Understand mistakes and improve learning.
- Participate in student discussions.
- Connect with classmates beyond classroom hours.

### 👨‍👩‍👦 3. Verified Guardian Portal

- Securely connect with a verified student.
- Monitor assignment completion.
- View published teacher feedback.
- Follow student learning progress.
- Understand teacher suggestions.
- Stay informed about academic activities.

### 🏫 4. School Administration

- Manage teachers and students.
- Organize classes and academic activities.
- Manage guardian verification.
- Monitor institutional learning activities.
- Support communication and coordination.

### 💬 5. Student Discussion Platform

- Discuss academic topics with classmates.
- Ask questions outside school hours.
- Encourage peer-to-peer learning.
- Support discussions during holidays.
- Build learning communities around shared subjects.

### 🤖 6. AI-Assisted Assignment Evaluation

- Extract readable content from submitted documents.
- Assist with mathematical evaluation.
- Identify uncertain content for human review.
- Generate explanatory feedback suggestions.
- Allow teachers to correct and approve results.

**Important:** AI assists teachers; it does not replace the teacher's final academic decision.

---

## 🔄 How Classora Works

```mermaid
flowchart TD
    A[Teacher Creates Assignment] --> B[Student Receives Assignment]
    B --> C[Student Uploads Work]
    C --> D[OCR Extracts Readable Content]
    D --> E[SymPy Checks Supported Mathematics]
    E --> F[Gemini AI Assists Evaluation]
    F --> G[Teacher Reviews and Corrects]
    G --> H[Teacher Approves Feedback]
    H --> I[Student Views Published Feedback]
    H --> J[Verified Guardian Views Progress]
    I --> K[Student Learns and Improves]
    K --> L[Discussion and Further Learning]
```

---

## 🧠 Technology Stack

| Technology | Purpose |
|---|---|
| React | Frontend user interface |
| TypeScript | Type-safe frontend development |
| Vite | Frontend development and build |
| Tailwind CSS | Responsive styling |
| Python | Backend development |
| FastAPI | Backend APIs and application logic |
| Supabase Auth | Authentication and session management |
| Google OAuth 2.0 | Google sign-in authorization |
| Supabase / SQLite | Hosted and local data storage, depending on environment |
| Google Gemini | AI-assisted interpretation and feedback |
| OCR | Extracting text from uploaded assignments |
| SymPy | Deterministic mathematical verification |

---

## ⚙️ Technology in Action

| Workflow | Technology Used |
|---|---|
| Google sign-in | OAuth 2.0 through the configured authentication provider |
| User authentication | Supabase Auth |
| Assignment creation | React + FastAPI |
| Document processing | Python + OCR |
| Mathematical checking | SymPy |
| AI-assisted feedback | Google Gemini |
| Data storage | Supabase / SQLite |
| Teacher review | Teacher Portal |
| Guardian access | Verified account and role-based permissions |

---

## 💡 Why We Built Classora

1. Reduce the time teachers spend checking assignments and preparing feedback.
2. Improve communication between teachers and students after school.
3. Help students connect and discuss academic topics.
4. Help teachers monitor lesson progress and complete the syllabus on time.
5. Keep students engaged through assignments and discussions during holidays.
6. Support collaboration between students from different schools where shared teaching is available.
7. Make test-copy checking and evaluation more organized.
8. Save and reuse assignments across academic years when the syllabus remains relevant.
9. Maintain student learning history and analyse topic-wise understanding.
10. Make guardians active learning partners through verified access to student progress and teacher feedback.

---

## 🌱 Expected Impact

| Beneficiary | Expected Benefit |
|---|---|
| Teachers | Less repetitive checking and communication |
| Students | Better feedback and learning collaboration |
| Guardians | More visibility into academic progress |
| Schools | Better academic coordination |
| Education Community | More connected learning beyond classrooms |

---

## 🛠️ Run Locally

### Prerequisites

- Node.js
- npm
- Python 3.12
- Git

### 1. Clone the repository

```bash
git clone https://github.com/stack-ved/classora.git
cd classora
```

### 2. Install frontend dependencies

```bash
npm --prefix frontend install
```

### 3. Start the frontend

```bash
npm --prefix frontend run dev
```

### 4. Start the backend

Open another terminal:

```bash
cd backend
```

Create and activate a virtual environment on Windows:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install dependencies:

```powershell
pip install -r requirements.txt
```

Start FastAPI:

```bash
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

**Note:** Configure the required environment variables before running the application. Never commit API keys, passwords or private credentials.

---

## 🔐 Security and Responsible AI

- Role-based access for platform users.
- Guardian verification before accessing linked student information.
- Teacher approval before publishing evaluation feedback.
- AI-generated suggestions are not treated as final grades.
- Sensitive configuration belongs in environment variables.
- Student information should only be accessible to authorized users.

---

## 🧪 Project Status

**Classora is developed as a hackathon prototype.**

The prototype focuses on demonstrating the core educational journey, connected user portals, assignment workflows, AI-assisted evaluation and guardian visibility.

Some integrations and capabilities may depend on deployment configuration or require further testing before real-world school-wide use.

---

## 🔮 Future Scope

- More advanced learning analytics.
- Expanded subject-wise evaluation.
- Improved cross-school learning communities.
- Additional guardian communication options.
- Better syllabus and curriculum tracking.
- More accessible learning experiences.

---

## 👨‍💻 Project Information

**Project:** Classora  
**Presented by:** Ved Prakash Joshi  
**Organization:** UDAAN Hackathon Project  
**Repository:** [stack-ved/classora](https://github.com/stack-ved/classora)

---

<div align="center">

### Building a More Connected Learning Experience.

**शिक्षक, विद्यार्थी र अभिभावकलाई एउटै सिकाइ यात्रामा जोड्दै।**

⭐ If you find Classora interesting, consider starring the repository!

</div>
