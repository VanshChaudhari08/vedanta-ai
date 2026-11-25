# Vedanta.ai - PostgreSQL Database Conversion & Setup Guide

This document explains how the **Vedanta.ai** platform database configuration has been updated to **PostgreSQL**, how to set up PostgreSQL in development/production, and how to execute schema migrations.

---

## 📁 Key Database Files Created

| File | Path | Description |
| :--- | :--- | :--- |
| **Django Settings** | [`vedanta/settings.py`](vedanta/settings.py) | Configured with `django.db.backends.postgresql` engine, environment variable overrides, and fallback. |
| **Django ORM Models** | [`vedanta/models.py`](vedanta/models.py) | Full object-relational mapping for `PlantSpecies`, `Disease`, `Treatment`, `DetectionSession`, `DetectionResult`, `DiagnosticReport`, `Feedback`, `AIModel`, `AdminLog`. |
| **Native PostgreSQL SQL Schema** | [`schema_postgresql.sql`](schema_postgresql.sql) | Standalone raw PostgreSQL SQL script with `CREATE TABLE`, `BIGSERIAL` PKs, FK constraints, indexes, and seed demo data. |
| **Data Dictionary (Markdown)** | [`DATA_DICTIONARY.md`](DATA_DICTIONARY.md) | Complete Data Dictionary defining tables, columns, data types, sizes, keys, nullability, defaults, and business rules. |
| **Data Dictionary (PDF)** | [`Vedanta_AI_Data_Dictionary.pdf`](Vedanta_AI_Data_Dictionary.pdf) | Publication-grade A4 PDF document containing full Data Dictionary specs. |
| **Migration Script** | [`migrate_to_postgresql.py`](migrate_to_postgresql.py) | Python setup and migration runner tool. |

---

## ⚙️ PostgreSQL Environment Variables

Add the following environment variables to your `.env` file or terminal session:

```bash
# PostgreSQL Connection Configuration
DB_ENGINE=postgresql
DB_NAME=plant_disease_db
DB_USER=postgres
DB_PASSWORD=1234
DB_HOST=localhost
DB_PORT=5432
```

---

## 🚀 Quick Setup Instructions

### Option 1: Using Django Migration Tool (Recommended for Python/Django)

1. **Install PostgreSQL Python Driver**:
   ```bash
   pip install psycopg2-binary
   ```

2. **Create the Database in PostgreSQL**:
   ```sql
   CREATE DATABASE vedanta_db;
   ```

3. **Run Migrations**:
   ```bash
   python manage.py makemigrations
   python manage.py migrate
   ```

---

### Option 2: Using Standalone PostgreSQL SQL Script (`psql`)

If you prefer running standard PostgreSQL SQL scripts directly into a PostgreSQL server instance (e.g. pgAdmin, Docker PostgreSQL, or command-line `psql`):

```bash
# Run schema and seed data import
psql -U postgres -d vedanta_db -f schema_postgresql.sql
```

---

## 📊 Database Entity Overview

```
USER (auth_user)
  ├── 1:N ──> DETECTION_SESSION (vedanta_detectionsession)
  │              └── 1:1 ──> DETECTION_RESULT (vedanta_detectionresult)
  │                             ├── 1:1 ──> DIAGNOSTIC_REPORT (vedanta_diagnosticreport)
  │                             └── N:1 ──> DISEASE (vedanta_disease)
  │              └── 1:1 ──> FEEDBACK (vedanta_feedback)
  └── 1:N ──> ADMIN_LOG (vedanta_adminlog)

PLANT_SPECIES (vedanta_plantspecies)
  └── 1:N ──> DISEASE (vedanta_disease)
                 └── 1:N ──> TREATMENT (vedanta_treatment)

AI_MODEL (vedanta_aimodel)
  └── 1:N ──> DETECTION_RESULT (vedanta_detectionresult)
```
