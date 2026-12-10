# SkillSync &mdash; Skill Gap Analysis & Career Guidance System

SkillSync is an intelligent web application designed for BCA final-year demonstration that helps students identify skill deficiencies and aligns their capabilities with target career roles.

---

## Tech Stack (Phases 1, 2, 3, 4 & 5)
- **Frontend**: HTML5, Vanilla CSS3 (Custom Design System), JavaScript, Bootstrap 5.3, Bootstrap Icons
- **Backend**: Python 3.12 / 3.13, Flask 3.1
- **ORM & Database**: Flask-SQLAlchemy 3.1, SQLite 3
- **Document & Resume / JD Parsing**: `pypdf` (PDF extraction), `python-docx` (DOCX extraction), UTF-8 / Latin-1 plain text parsing
- **Skill Extraction & Normalization Engine**: Boundary-aware Keyword & Alias Matching Engine backed strictly by curated JSON taxonomy
- **Skill Gap & Match Score Engine**: Mathematical competency evaluation with alias normalization, gap partitioning (matched vs missing), and dynamic recalculation
- **Personalized Roadmap & Career Recommendations Engine**: Developmental stage sequencer organizing missing skills with verified official tutorials & documentation, paired with mathematical role-matching recommendations
- **Security**: Werkzeug PBKDF2 Password Hashing, Session-based Protected Access, Secure Filenames & Owner-validated Downloads

---

## Project Structure
```text
skillsync/
│
├── config.py                 # Application configuration & secrets
├── extensions.py             # SQLAlchemy instance initialization
├── models.py                 # User, UserProfile, Resume, JobDescription, SkillAnalysis, LearningRoadmap, & CareerRecommendation models
├── app.py                    # Application factory & entry point
├── requirements.txt          # Python dependencies
├── .gitignore                # Git ignore rules
│
├── instance/
│   └── skillsync.db          # Auto-generated SQLite database
│
├── uploads/
│   ├── resumes/              # Secure private resume storage (non-public)
│   └── job_descriptions/     # Secure private JD storage (non-public)
│
├── data/
│   ├── skills_taxonomy.json  # Maintainable skills dictionary with aliases
│   ├── career_roles.json     # Curated industry-standard career roles catalog
│   └── learning_resources.json # Verified learning resources, topics & tutorials
│
├── modules/
│   ├── auth/                 # Authentication blueprint (Login/Register/Logout)
│   │   ├── __init__.py
│   │   ├── routes.py
│   │   └── utils.py          # @login_required decorator & validation
│   ├── dashboard/            # Protected dashboard blueprint
│   │   ├── __init__.py
│   │   └── routes.py
│   ├── profile/              # User Profile & Resume Parsing blueprint
│   │   ├── __init__.py
│   │   ├── parser.py         # PDF/DOCX/TXT text & alias-based skill matcher
│   │   └── routes.py         # Profile edit, upload, sync, & secure download
│   ├── career/               # Unified Career Target & JD blueprint (Phase 3)
│   │   ├── __init__.py
│   │   └── routes.py         # Predefined selection, JD paste/upload, skill sync, switch target
│   ├── analysis/             # Skill Gap Analysis & Match Score blueprint (Phase 4)
│   │   ├── __init__.py
│   │   ├── engine.py         # Strict taxonomy normalization, gap calculation, & freshness verification
│   │   └── routes.py         # Results page & manual recalculation route
│   └── roadmap/              # Personalized Roadmap & Recommendations blueprint (Phase 5)
│       ├── __init__.py
│       ├── engine.py         # Stage sequencing, verified resources catalog & role recommendations
│       └── routes.py         # Roadmap view, career matching, regenerate & target role selection
│
├── templates/
│   ├── base.html             # Master layout template
│   ├── auth/
│   │   ├── login.html        # Modern login interface
│   │   └── register.html     # Registration interface with live match check
│   ├── dashboard/
│   │   └── index.html        # Authenticated career-hub dashboard with telemetry
│   ├── profile/
│   │   └── index.html        # Profile management & resume skill extraction UI
│   ├── career/
│   │   └── index.html        # Unified career role selection & JD upload hub (Phase 3)
│   ├── analysis/
│   │   └── index.html        # Skill gap analysis results & match score UI (Phase 4)
│   ├── roadmap/
│   │   └── index.html        # Personalized sequential roadmap & career recommendations UI (Phase 5)
│   ├── components/
│   │   ├── navbar.html       # Navigation bar with user dropdown
│   │   ├── alerts.html       # Flash message alerts
│   │   └── footer.html       # Project footer
│   └── errors/
│       ├── 404.html          # Page not found error page
│       └── 500.html          # Server error page
│
├── static/
│   ├── css/
│   │   └── style.css         # Custom modern design tokens & aesthetics
│   └── js/
│       └── main.js           # Password toggles & toast handling
│
└── tests/
    ├── test_phase1.py        # Authentication & session tests (6 tests)
    ├── test_phase2.py        # Profile, resume parsing, & security tests (7 tests)
    ├── test_phase3.py        # Unified role selection & JD upload tests (10 tests)
    ├── test_phase4.py        # Skill gap analysis & match score tests (13 tests)
    └── test_phase5.py        # Roadmap & career recommendations tests (15 tests)
```

---

## How to Run on Windows

### 1. Open PowerShell / Command Prompt in the project folder:
```powershell
cd D:\skillsync
```

### 2. Activate the Virtual Environment:
```powershell
.\venv\Scripts\activate
```

*(If you ever need to recreate the environment from scratch)*:
```powershell
py -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Run the Automated Tests (All 51 Unit & Integration Tests across Phases 1, 2, 3, 4, & 5):
```powershell
python -m unittest discover tests
```

### 4. Start the Application:
```powershell
python app.py
```

### 5. Access the Web Application:
Open your web browser and navigate to:
```
http://127.0.0.1:5000
```
