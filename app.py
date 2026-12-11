"""
Main Flask Application for the Digital Queue Management System for Health Camps.
Handles patient registration, automatic token generation, live queue tracking,
admin authentication, CSRF protection, and department-wise queue management.
"""

import csv
from functools import wraps
import hmac
import io
import re
import secrets
from typing import Any, Dict, List, Optional, Tuple

from flask import (
    Flask,
    Response,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from config import Config
from database import (
    VALID_AVAILABILITY,
    VALID_STATUSES,
    call_next_patient_in_department,
    get_all_departments,
    get_dashboard_metrics,
    get_department_by_id,
    get_department_by_slug,
    get_live_queue_summary,
    get_patients_filtered,
    get_token_status,
    init_db,
    register_patient_with_token,
    save_patient_feedback,
    today_str,
    update_department_doctor_status,
    update_patient_status,
    verify_admin_credentials,
)


app = Flask(__name__)
app.config.from_object(Config)

# Ensure database tables and initial seed data exist at startup
init_db(app.config["DATABASE_PATH"])


# ---------------------------------------------------------------------------
# Security Helpers: CSRF Protection, Input Sanitization, Admin Auth Decorator
# ---------------------------------------------------------------------------

def get_csrf_token() -> str:
    """Retrieve or generate a per-session CSRF token."""
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


@app.before_request
def csrf_protect() -> None:
    """Validate CSRF token on every state-changing HTTP request."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        session_token = session.get("csrf_token")
        submitted_token = (
            request.form.get("csrf_token")
            or request.headers.get("X-CSRF-Token")
            or ""
        )
        if not session_token or not submitted_token:
            abort(403, description="Missing CSRF security token. Please refresh and try again.")
        if not hmac.compare_digest(session_token, submitted_token):
            abort(403, description="Invalid CSRF security token. Please refresh and try again.")


@app.after_request
def add_security_headers(response: Response) -> Response:
    """Attach standard browser security headers to every HTTP response."""
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.context_processor
def inject_globals() -> Dict[str, Any]:
    """Expose global template variables like CSRF token, camp info, and auth state."""
    return {
        "csrf_token": get_csrf_token(),
        "camp_name": Config.CAMP_NAME,
        "camp_subtitle": Config.CAMP_SUBTITLE,
        "is_admin": bool(session.get("admin_id")),
        "admin_name": session.get("admin_name", ""),
        "today_date": today_str(),
    }


def admin_required(view_func):
    """Protect administrative endpoints so only logged-in admins can access them."""
    @wraps(view_func)
    def wrapped_view(*args, **kwargs):
        if not session.get("admin_id"):
            flash("Please log in as an administrator to access this page.", "warning")
            return redirect(url_for("admin_login", next=request.path))
        return view_func(*args, **kwargs)
    return wrapped_view


def clean_text(value: str, max_len: int = 120) -> str:
    """Strip control characters and excess whitespace from user input."""
    cleaned = re.sub(r"[\x00-\x1f\x7f]+", " ", value or "").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:max_len]


def validate_registration_form(form: Any) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """Validate and sanitize patient registration fields."""
    errors: List[str] = []

    patient_name = clean_text(form.get("patient_name", ""), 80)
    if len(patient_name) < 2 or not re.match(r"^[A-Za-z.\s'-]+$", patient_name):
        errors.append("Please enter a valid full name (letters, spaces, hyphens, or periods).")

    age_raw = form.get("age", "").strip()
    age: Optional[int] = None
    try:
        age = int(age_raw)
        if age < 0 or age > 120:
            errors.append("Age must be between 0 and 120 years.")
    except ValueError:
        errors.append("Please enter a valid numeric age.")

    gender = form.get("gender", "").strip()
    if gender not in ("Male", "Female", "Other"):
        errors.append("Please select a valid gender.")

    phone_digits = re.sub(r"\D", "", form.get("phone", ""))
    if len(phone_digits) != 10:
        errors.append("Please enter a valid 10-digit mobile number.")

    village_or_address = clean_text(form.get("village_or_address", ""), 120)
    symptoms = clean_text(form.get("symptoms", ""), 200)

    dept_raw = form.get("department_id", "").strip()
    department_id: Optional[int] = None
    try:
        department_id = int(dept_raw)
        if not get_department_by_id(department_id, app.config["DATABASE_PATH"]):
            errors.append("Selected medical department was not found.")
    except ValueError:
        errors.append("Please select a medical department.")

    if errors:
        return None, errors

    return {
        "patient_name": patient_name,
        "age": age,
        "gender": gender,
        "phone": phone_digits,
        "village_or_address": village_or_address,
        "symptoms": symptoms,
        "department_id": department_id,
    }, []


def safe_csv_cell(value: Any) -> str:
    """Prevent CSV formula injection when opening exported reports in Excel."""
    text = str(value if value is not None else "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


# ---------------------------------------------------------------------------
# Public / Patient Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    """1. Home Page: Overview, department cards, live camp counters, and quick links."""
    queue_summary = get_live_queue_summary(db_path=app.config["DATABASE_PATH"])
    metrics = get_dashboard_metrics(db_path=app.config["DATABASE_PATH"])
    return render_template(
        "index.html",
        queue_summary=queue_summary,
        metrics=metrics,
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    """2. Patient Registration Page: Validate input and generate unique department token."""
    departments = get_all_departments(app.config["DATABASE_PATH"])
    preselected_slug = request.args.get("dept", "").strip()
    preselected_id: Optional[int] = None
    if preselected_slug:
        matched = get_department_by_slug(preselected_slug, app.config["DATABASE_PATH"])
        if matched:
            preselected_id = matched["id"]

    if request.method == "POST":
        cleaned, errors = validate_registration_form(request.form)
        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "register.html",
                departments=departments,
                form_data=request.form,
                preselected_id=preselected_id,
            ), 400

        assert cleaned is not None
        try:
            patient = register_patient_with_token(
                patient_name=cleaned["patient_name"],
                age=cleaned["age"],
                gender=cleaned["gender"],
                phone=cleaned["phone"],
                village_or_address=cleaned["village_or_address"],
                symptoms=cleaned["symptoms"],
                department_id=cleaned["department_id"],
                db_path=app.config["DATABASE_PATH"],
            )
        except Exception as exc:
            flash(f"Could not complete registration: {exc}", "danger")
            return render_template(
                "register.html",
                departments=departments,
                form_data=request.form,
                preselected_id=preselected_id,
            ), 500

        # Track this browser's newly issued token so the patient sees their full slip
        own_tokens = list(session.get("own_tokens", []))
        if patient["token_number"] not in own_tokens:
            own_tokens.append(patient["token_number"])
            session["own_tokens"] = own_tokens[-10:]

        flash(
            f"Registration successful! Your token number is {patient['token_number']}.",
            "success",
        )
        return redirect(url_for("token_page", token_number=patient["token_number"]))

    return render_template(
        "register.html",
        departments=departments,
        form_data={},
        preselected_id=preselected_id,
    )


@app.route("/token")
@app.route("/token/<token_number>")
def token_page(token_number: Optional[str] = None):
    """
    3. Token Generation & Status Lookup Page.
    Displays full slip only to the registering browser session or logged-in admin;
    public lookups show privacy-masked details.
    """
    query_token = (token_number or request.args.get("token", "")).strip().upper()
    token_info = None
    show_private_details = False

    if query_token:
        token_info = get_token_status(query_token, db_path=app.config["DATABASE_PATH"])
        if not token_info:
            flash(
                f"No registration found today for token '{query_token}'. Please check the code.",
                "warning",
            )
        else:
            own_tokens = session.get("own_tokens", [])
            show_private_details = bool(
                session.get("admin_id") or query_token in own_tokens
            )

    return render_template(
        "token.html",
        query_token=query_token,
        token_info=token_info,
        show_private_details=show_private_details,
    )


@app.route("/queue")
def live_queue():
    """4. Live Queue Status Page: Auto-refreshing department display board (no PII)."""
    queue_summary = get_live_queue_summary(db_path=app.config["DATABASE_PATH"])
    return render_template("live_queue.html", queue_summary=queue_summary)


@app.route("/departments")
@app.route("/departments/<slug>")
def department_queue_public(slug: Optional[str] = None):
    """8. Department-wise Queue Page (public view without confidential PII)."""
    departments = get_live_queue_summary(db_path=app.config["DATABASE_PATH"])
    selected_dept = None
    if slug:
        selected_dept = next((d for d in departments if d["slug"] == slug), None)
        if not selected_dept:
            abort(404)
    elif departments:
        selected_dept = departments[0]

    patients_in_dept: List[Dict[str, Any]] = []
    if selected_dept:
        raw_patients = get_patients_filtered(
            target_date=today_str(),
            department_id=selected_dept["id"],
            db_path=app.config["DATABASE_PATH"],
        )
        # Only expose full patient fields to authenticated admins
        if session.get("admin_id"):
            patients_in_dept = raw_patients
        else:
            patients_in_dept = [
                {
                    "token_number": p["token_number"],
                    "queue_status": p["queue_status"],
                    "registration_time": p["registration_time"],
                    "called_at": p["called_at"],
                }
                for p in raw_patients
            ]

    return render_template(
        "department_queue.html",
        departments=departments,
        selected_dept=selected_dept,
        patients_in_dept=patients_in_dept,
        admin_mode=bool(session.get("admin_id")),
    )


@app.route("/feedback", methods=["POST"])
def submit_feedback():
    """Record optional patient feedback associated with a valid today's token."""
    token_number = clean_text(request.form.get("token_number", ""), 20).upper()
    comments = clean_text(request.form.get("comments", ""), 400)
    try:
        rating = int(request.form.get("rating", "0"))
    except ValueError:
        rating = 0

    if not token_number or rating < 1 or rating > 5:
        flash("Please provide a valid token number and a rating from 1 to 5.", "danger")
        return redirect(url_for("token_page", token_number=token_number or None))

    saved = save_patient_feedback(
        token_number=token_number,
        rating=rating,
        comments=comments,
        db_path=app.config["DATABASE_PATH"],
    )
    if saved:
        flash("Thank you! Your feedback has been recorded for the health camp team.", "success")
    else:
        flash("Feedback could not be saved. Token not found for today.", "warning")

    return redirect(url_for("token_page", token_number=token_number))


# ---------------------------------------------------------------------------
# JSON APIs for Auto-Refresh Queue Polling (No Confidential PII Exposed)
# ---------------------------------------------------------------------------

@app.route("/api/queue-status")
def api_queue_status():
    """Return live queue board summary as JSON for real-time polling."""
    summary = get_live_queue_summary(db_path=app.config["DATABASE_PATH"])
    return jsonify(
        {
            "date": today_str(),
            "departments": summary,
        }
    )


@app.route("/api/token/<token_number>")
def api_token_status(token_number: str):
    """Return non-confidential live status for a single token."""
    info = get_token_status(token_number, db_path=app.config["DATABASE_PATH"])
    if not info:
        return jsonify({"found": False, "error": "Token not found for today."}), 404

    return jsonify(
        {
            "found": True,
            "token_number": info["token_number"],
            "department_name": info["department_name"],
            "room_number": info["room_number"],
            "doctor_name": info["doctor_name"],
            "doctor_availability": info["doctor_availability"],
            "queue_status": info["queue_status"],
            "patients_ahead": info["patients_ahead"],
            "estimated_wait_minutes": info["estimated_wait_minutes"],
            "currently_serving_token": info["currently_serving_token"],
            "registration_time": info["registration_time"],
        }
    )


# ---------------------------------------------------------------------------
# Admin Authentication & Management Routes
# ---------------------------------------------------------------------------

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    """5. Admin Login Page: Authenticate administrator against hashed credentials."""
    if session.get("admin_id"):
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":
        username = clean_text(request.form.get("username", ""), 50)
        password = request.form.get("password", "")

        if not username or not password:
            flash("Username and password are required.", "danger")
            return render_template("admin_login.html"), 400

        admin = verify_admin_credentials(
            username=username,
            password=password,
            check_fn=check_password_hash,
            db_path=app.config["DATABASE_PATH"],
        )
        if not admin:
            flash("Invalid administrator username or password.", "danger")
            return render_template("admin_login.html"), 401

        # Regenerate session state on login while keeping fresh CSRF token
        session.clear()
        session.permanent = True
        session["admin_id"] = admin["id"]
        session["admin_username"] = admin["username"]
        session["admin_name"] = admin["full_name"]
        session["csrf_token"] = secrets.token_urlsafe(32)

        flash(f"Welcome back, {admin['full_name']}.", "success")
        next_url = request.args.get("next", "")
        if next_url.startswith("/") and not next_url.startswith("//"):
            return redirect(next_url)
        return redirect(url_for("admin_dashboard"))

    return render_template("admin_login.html")


@app.route("/admin/logout", methods=["POST"])
@admin_required
def admin_logout():
    """Log out administrator securely via CSRF-protected POST."""
    session.clear()
    flash("You have been safely logged out.", "info")
    return redirect(url_for("admin_login"))


@app.route("/admin/dashboard")
@admin_required
def admin_dashboard():
    """6. Admin Dashboard: Metrics, Call Next Patient controls, doctor status, SMS/feedback."""
    metrics = get_dashboard_metrics(db_path=app.config["DATABASE_PATH"])
    queue_summary = get_live_queue_summary(db_path=app.config["DATABASE_PATH"])
    return render_template(
        "admin_dashboard.html",
        metrics=metrics,
        queue_summary=queue_summary,
    )


@app.route("/admin/patients")
@admin_required
def patient_records():
    """7. Patient Records Page: View, search, filter, and update patient records."""
    departments = get_all_departments(app.config["DATABASE_PATH"])
    selected_date = request.args.get("date", today_str()).strip()
    dept_filter_raw = request.args.get("department_id", "").strip()
    status_filter = request.args.get("status", "").strip()
    search_query = clean_text(request.args.get("q", ""), 60)

    dept_filter: Optional[int] = None
    if dept_filter_raw.isdigit():
        dept_filter = int(dept_filter_raw)

    patients = get_patients_filtered(
        target_date=selected_date or None,
        department_id=dept_filter,
        status=status_filter if status_filter in VALID_STATUSES else None,
        search=search_query or None,
        db_path=app.config["DATABASE_PATH"],
    )

    return render_template(
        "patient_records.html",
        patients=patients,
        departments=departments,
        selected_date=selected_date,
        dept_filter=dept_filter,
        status_filter=status_filter,
        search_query=search_query,
        valid_statuses=VALID_STATUSES,
    )


@app.route("/admin/departments")
@app.route("/admin/departments/<slug>")
@admin_required
def admin_department_queue(slug: Optional[str] = None):
    """8. Admin Department-wise Queue Management Page."""
    return department_queue_public(slug=slug)


@app.route("/admin/call-next/<int:dept_id>", methods=["POST"])
@admin_required
def admin_call_next(dept_id: int):
    """Complete current Serving patient and call the next Waiting patient in department."""
    try:
        completed_prev, called = call_next_patient_in_department(
            department_id=dept_id,
            db_path=app.config["DATABASE_PATH"],
        )
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(request.referrer or url_for("admin_dashboard"))

    if called:
        msg = f"Called {called['token_number']} ({called['patient_name']}) to {called['room_number']}."
        if completed_prev:
            msg = f"Previous patient marked Completed. {msg}"
        flash(msg, "success")
    elif completed_prev:
        flash("Current patient marked Completed. No more patients waiting in this queue.", "info")
    else:
        flash("Queue is empty — no waiting patients to call in this department.", "warning")

    return redirect(request.referrer or url_for("admin_dashboard"))


@app.route("/admin/patient/<int:patient_id>/status", methods=["POST"])
@admin_required
def admin_update_patient_status(patient_id: int):
    """Update an individual patient's status (Waiting / Serving / Completed / Skipped)."""
    new_status = request.form.get("status", "").strip()
    if new_status not in VALID_STATUSES:
        flash("Invalid queue status selected.", "danger")
        return redirect(request.referrer or url_for("patient_records"))

    updated = update_patient_status(
        patient_id=patient_id,
        new_status=new_status,
        db_path=app.config["DATABASE_PATH"],
    )
    if not updated:
        flash("Patient record not found.", "warning")
    else:
        flash(
            f"Updated token {updated['token_number']} status to {updated['queue_status']}.",
            "success",
        )
    return redirect(request.referrer or url_for("patient_records"))


@app.route("/admin/department/<int:dept_id>/doctor", methods=["POST"])
@admin_required
def admin_update_doctor(dept_id: int):
    """Update doctor availability and name for a department."""
    availability = request.form.get("doctor_availability", "").strip()
    doctor_name = clean_text(request.form.get("doctor_name", ""), 80)

    if availability not in VALID_AVAILABILITY:
        flash("Invalid doctor availability status.", "danger")
        return redirect(url_for("admin_dashboard"))

    ok = update_department_doctor_status(
        department_id=dept_id,
        availability=availability,
        doctor_name=doctor_name or None,
        db_path=app.config["DATABASE_PATH"],
    )
    if ok:
        flash("Doctor availability updated successfully.", "success")
    else:
        flash("Department not found.", "warning")
    return redirect(request.referrer or url_for("admin_dashboard"))


@app.route("/admin/export-csv")
@admin_required
def admin_export_csv():
    """Export filtered or today's patient queue report as a downloadable CSV."""
    selected_date = request.args.get("date", today_str()).strip()
    dept_raw = request.args.get("department_id", "").strip()
    dept_id = int(dept_raw) if dept_raw.isdigit() else None

    rows = get_patients_filtered(
        target_date=selected_date or None,
        department_id=dept_id,
        db_path=app.config["DATABASE_PATH"],
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Patient ID",
            "Token Number",
            "Patient Name",
            "Age",
            "Gender",
            "Phone",
            "Village/Address",
            "Department",
            "Room",
            "Queue Status",
            "Registration Date",
            "Registration Time",
            "Called At",
            "Completed At",
        ]
    )

    for r in rows:
        writer.writerow(
            [
                safe_csv_cell(r["id"]),
                safe_csv_cell(r["token_number"]),
                safe_csv_cell(r["patient_name"]),
                safe_csv_cell(r["age"]),
                safe_csv_cell(r["gender"]),
                safe_csv_cell(r["phone"]),
                safe_csv_cell(r["village_or_address"]),
                safe_csv_cell(r["department_name"]),
                safe_csv_cell(r["room_number"]),
                safe_csv_cell(r["queue_status"]),
                safe_csv_cell(r["registration_date"]),
                safe_csv_cell(r["registration_time"]),
                safe_csv_cell(r["called_at"] or ""),
                safe_csv_cell(r["completed_at"] or ""),
            ]
        )

    filename = f"health_camp_report_{selected_date or 'all'}.csv"
    return Response(
        output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# Friendly Error Handlers
# ---------------------------------------------------------------------------

@app.errorhandler(403)
def forbidden_error(error):
    return render_template(
        "error.html",
        code=403,
        title="Security Verification Failed",
        message=getattr(error, "description", "Your request could not be verified."),
    ), 403


@app.errorhandler(404)
def not_found_error(error):
    return render_template(
        "error.html",
        code=404,
        title="Page Not Found",
        message="The page or queue record you requested does not exist.",
    ), 404


@app.errorhandler(500)
def internal_error(error):
    return render_template(
        "error.html",
        code=500,
        title="Unexpected Server Error",
        message="Something went wrong on the server. Please try again.",
    ), 500


if __name__ == "__main__":
    init_db(app.config["DATABASE_PATH"])
    app.run(host="127.0.0.1", port=5000, debug=True)
