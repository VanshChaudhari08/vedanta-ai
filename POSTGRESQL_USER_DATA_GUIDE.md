# Vedanta.ai - PostgreSQL Database Table Mapping & Inspection Guide

This guide explains **where every piece of data is stored in PostgreSQL** (`plant_disease_db`) and provides **step-by-step commands** to view user details, scan sessions, AI results, and admin logs.

---

## 🗂️ Step 1: Data Storage Location Mapping (Which Table Stores What)

| Feature / User Action | PostgreSQL Table Name | Stored Columns & Details |
| :--- | :--- | :--- |
| **User Registration & Account Details** | `auth_user` | `id`, `username`, `email`, `password` (Hashed), `first_name`, `last_name`, `is_active`, `is_staff`, `date_joined`, `last_login` |
| **Plant Species Catalog** | `vedanta_plantspecies` | `id`, `common_name`, `scientific_name`, `category`, `description`, `created_at` |
| **Plant Disease Catalog** | `vedanta_disease` | `id`, `species_id` (FK), `disease_name`, `scientific_name`, `symptoms`, `severity_level` |
| **Organic & Chemical Treatments** | `vedanta_treatment` | `id`, `disease_id` (FK), `title`, `chemical_treatment`, `organic_treatment`, `preventive_measures` |
| **User Scan Upload Sessions** | `vedanta_detectionsession` | `id`, `user_id` (FK), `input_type` ('Image'/'Video'), `image_path`, `video_path`, `status`, `created_at` |
| **AI Detection Predictions** | `vedanta_detectionresult` | `id`, `session_id` (FK), `disease_id` (FK), `model_id` (FK), `confidence_score`, `affected_percentage`, `detected_at` |
| **Exported A4 PDF Reports** | `vedanta_diagnosticreport` | `id`, `result_id` (FK), `user_id` (FK), `pdf_path`, `generated_at`, `download_count` |
| **User Model Accuracy Feedback** | `vedanta_feedback` | `id`, `session_id` (FK), `user_id` (FK), `rating` (1-5), `is_accurate`, `comments`, `submitted_at` |
| **AI Computer Vision Models** | `vedanta_aimodel` | `id`, `model_name`, `version`, `architecture`, `accuracy_score`, `is_active` |
| **Training Datasets** | `vedanta_dataset` | `id`, `name`, `total_samples`, `storage_path`, `updated_at` |
| **Admin Audit Trail Logs** | `vedanta_adminlog` | `id`, `admin_user_id` (FK), `action_type`, `details`, `timestamp` |

---

## 🔍 Step 2: How to View Stored User Details (3 Methods)

### Method A: Using `psql` Command Line Interface

Open Command Prompt or Terminal and connect to PostgreSQL:

```bash
# 1. Connect to PostgreSQL plant_disease_db database
psql -U postgres -d plant_disease_db
```

Run SQL Queries:

```sql
-- View all registered user details
SELECT id, username, email, first_name, last_name, is_active, date_joined 
FROM auth_user;

-- View user scan upload sessions
SELECT s.id AS session_id, u.email, s.input_type, s.image_path, s.created_at
FROM vedanta_detectionsession s
LEFT JOIN auth_user u ON s.user_id = u.id;

-- View AI detection results for user scans
SELECT r.id AS result_id, d.disease_name, r.confidence_score, r.affected_percentage, r.detected_at
FROM vedanta_detectionresult r
JOIN vedanta_disease d ON r.disease_id = d.id;
```

---

### Method B: Using Django Interactive Shell

In project terminal run:

```bash
python manage.py shell
```

Inside Python shell run:

```python
from django.contrib.auth import get_user_model
from vedanta.models import DetectionSession, DetectionResult

User = get_user_model()

# 1. Print all registered users stored in Database
print("=== REGISTERED USERS IN POSTGRESQL ===")
for u in User.objects.all():
    print(f"ID: {u.id} | Email: {u.email} | Name: {u.first_name} {u.last_name} | Active: {u.is_active} | Joined: {u.date_joined}")

# 2. Print User Detection Sessions
print("\n=== USER DETECTION SESSIONS ===")
for s in DetectionSession.objects.all():
    print(f"Session #{s.id} | User: {s.user.email if s.user else 'Anonymous'} | File: {s.image_path} | Status: {s.status}")
```

---

### Method C: Using Admin Panel UI (Browser)

1. Open `http://127.0.0.1:8000/admin-login/` in browser.
2. Log in with Admin credentials:
   - **Email**: `admin@vedanta.ai`
   - **Password**: `admin123`
3. Navigate to **User Management** at `http://127.0.0.1:8000/admin/users/`.
4. Here you can see, search, filter, activate/deactivate, or delete any registered user in the database.

---

### Method D: Using pgAdmin 4 / DBeaver Graphical Client

1. Open **pgAdmin 4** or **DBeaver**.
2. Connect to Server: `localhost:5432`, Username: `postgres`, Password: `1234`.
3. Expand **Databases** -> **`plant_disease_db`** -> **Schemas** -> **public** -> **Tables**.
4. Right click on **`auth_user`** -> **View/Edit Data** -> **All Rows**.
