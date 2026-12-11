# Digital Queue Management System for Health Camps (CareQueue)

A complete, responsive, full-stack web application built with **HTML5, CSS3, JavaScript, Python (Flask), and SQLite** to digitize patient registration, department-wise token generation, live queue displays, and camp administration for community health camps.

---

## Project Architecture & Folder Structure

```text
health-camp-queue/
├── app.py                     # Main Flask application, routes, CSRF, validation, APIs
├── config.py                  # App settings, secret key management, 5 department seeds
├── database.py                # SQLite schema, atomic token generation, queue queries
├── requirements.txt           # Python dependencies (Flask, Werkzeug)
├── .gitignore                 # Git ignore rules
├── README.md                  # Documentation, setup, test cases & presentation guide
├── instance/                  # Auto-created directory holding health_camp.db & .secret_key
├── static/
│   ├── css/
│   │   └── style.css          # Healthcare-themed responsive CSS3 (white, teal, clinical blue)
│   └── js/
│       └── main.js            # Auto-refresh polling, validation, offline QR SVG generator
└── templates/
    ├── base.html              # Shared navigation bar, flash alerts, footer
    ├── index.html             # 1. Home Page
    ├── register.html          # 2. Patient Registration Page
    ├── token.html             # 3. Token Generation & Status Lookup Page
    ├── live_queue.html        # 4. Live Queue Status Display Page
    ├── admin_login.html       # 5. Admin Login Page
    ├── admin_dashboard.html   # 6. Admin Dashboard
    ├── patient_records.html   # 7. Patient Records Management Page
    ├── department_queue.html  # 8. Department-wise Queue Page
    └── error.html             # Friendly 403 / 404 / 500 error page
```

---

## Installation & Execution (Visual Studio Code)

### Prerequisites
- **Python 3.10+** installed and added to PATH
- **Visual Studio Code** with the Python extension

### Step 1: Open Project in VS Code
Open the folder `health-camp-queue` in Visual Studio Code (`File > Open Folder...`).

### Step 2: Create & Activate Virtual Environment
Open the VS Code terminal (`Ctrl + ` `) and run:

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Step 3: Run the Application
```bash
python app.py
```
Then open your browser and visit:
- **Public Portal:** `http://127.0.0.1:5000/`
- **Admin Login:** `http://127.0.0.1:5000/admin/login`
  - Default Username: `admin`
  - Default Password: `HealthCamp@2026`

*(You can override defaults using environment variables `CAMP_ADMIN_USER`, `CAMP_ADMIN_PASS`, and `SECRET_KEY`.)*
