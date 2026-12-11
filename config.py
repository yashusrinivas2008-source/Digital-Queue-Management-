"""
Application configuration for the Digital Queue Management System for Health Camps.
"""

from datetime import timedelta
import os
import secrets


BASE_DIR = os.path.abspath(os.path.dirname(__file__))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
os.makedirs(INSTANCE_DIR, exist_ok=True)


def _load_or_create_secret_key() -> str:
    """Return SECRET_KEY from environment or persist a secure local key in instance/."""
    env_key = os.environ.get("SECRET_KEY")
    if env_key:
        return env_key

    key_file = os.path.join(INSTANCE_DIR, ".secret_key")
    if os.path.exists(key_file):
        with open(key_file, "r", encoding="utf-8") as f:
            stored = f.read().strip()
            if stored:
                return stored

    generated = secrets.token_hex(32)
    with open(key_file, "w", encoding="utf-8") as f:
        f.write(generated)
    return generated


class Config:
    """Flask and security configuration settings."""

    SECRET_KEY = _load_or_create_secret_key()
    DATABASE_PATH = os.environ.get(
        "HEALTH_CAMP_DB",
        os.path.join(INSTANCE_DIR, "health_camp.db"),
    )

    # Secure session cookie settings
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=4)

    # Default admin account (seeded once on first initialization)
    DEFAULT_ADMIN_USERNAME = os.environ.get("CAMP_ADMIN_USER", "admin")
    DEFAULT_ADMIN_PASSWORD = os.environ.get("CAMP_ADMIN_PASS", "HealthCamp@2026")
    DEFAULT_ADMIN_FULLNAME = "Camp Coordinator"

    # Camp metadata
    CAMP_NAME = "Community Health & Wellness Camp"
    CAMP_SUBTITLE = "Free Primary Care & Specialty Consultation"

    # Predefined medical departments
    DEPARTMENTS = [
        {
            "name": "General Medicine",
            "code": "GM",
            "slug": "general-medicine",
            "room_number": "Room 101",
            "doctor_name": "Dr. Ananya Sharma",
            "avg_consult_minutes": 8,
            "description": "Fever, blood pressure, diabetes screening, and general consultations.",
        },
        {
            "name": "Dental",
            "code": "DN",
            "slug": "dental",
            "room_number": "Room 102",
            "doctor_name": "Dr. Rajesh Nair",
            "avg_consult_minutes": 12,
            "description": "Oral checkups, dental hygiene guidance, and toothache care.",
        },
        {
            "name": "Eye Care",
            "code": "EC",
            "slug": "eye-care",
            "room_number": "Room 103",
            "doctor_name": "Dr. Meera Iyer",
            "avg_consult_minutes": 10,
            "description": "Vision screening, cataract checks, and prescription guidance.",
        },
        {
            "name": "Pediatrics",
            "code": "PD",
            "slug": "pediatrics",
            "room_number": "Room 104",
            "doctor_name": "Dr. Vikram Kulkarni",
            "avg_consult_minutes": 10,
            "description": "Child health checkups, nutrition advice, and immunization review.",
        },
        {
            "name": "Women's Health",
            "code": "WH",
            "slug": "womens-health",
            "room_number": "Room 105",
            "doctor_name": "Dr. Priya Deshmukh",
            "avg_consult_minutes": 12,
            "description": "Maternal care, anemia screening, and women's wellness consultation.",
        },
    ]
