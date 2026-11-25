# Vedanta.ai - System Data Dictionary

**Project Name**: Vedanta.ai - Plant Disease Detection Platform  
**Database System**: PostgreSQL (`plant_disease_db`) / SQLite Fallback  
**Document Version**: 1.0.0  
**Last Updated**: October 09, 2026  

---

## Executive Overview

This **Data Dictionary** defines the schema architecture, entity definitions, attribute metadata, field constraints, key relationships, data types, and business rules for the **Vedanta.ai** database (`plant_disease_db`).

---

## Table of Contents
1. [Module 1: User & Authentication Management](#1-module-1-user--authentication-management)
   - [`auth_user`](#11-table-auth_user)
2. [Module 2: Plant Knowledge & Treatment Catalog](#2-module-2-plant-knowledge--treatment-catalog)
   - [`vedanta_plantspecies`](#21-table-vedanta_plantspecies)
   - [`vedanta_disease`](#22-table-vedanta_disease)
   - [`vedanta_treatment`](#23-table-vedanta_treatment)
3. [Module 3: AI Detection & Diagnostics](#3-module-3-ai-detection--diagnostics)
   - [`vedanta_detectionsession`](#31-table-vedanta_detectionsession)
   - [`vedanta_aimodel`](#32-table-vedanta_aimodel)
   - [`vedanta_detectionresult`](#33-table-vedanta_detectionresult)
   - [`vedanta_diagnosticreport`](#34-table-vedanta_diagnosticreport)
   - [`vedanta_feedback`](#35-table-vedanta_feedback)
4. [Module 4: Admin System Logs](#4-module-4-admin-system-logs)
   - [`vedanta_adminlog`](#43-table-vedanta_adminlog)

---

## 1. Module 1: User & Authentication Management

### 1.1 Table: `auth_user`
- **Description**: Stores user accounts for both Farmers/Agronomists and System Administrators.
- **Primary Key**: `id`

| Column Name | Data Type | Length | Key | Null | Default | Description / Business Rules |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `id` | `INTEGER` / `SERIAL` | 4 bytes | **PK** | No | Auto-increment | Unique identifier for each user account. |
| `username` | `VARCHAR` | 150 | **UK** | No | None | Unique login username (mapped to user email). |
| `email` | `VARCHAR` | 254 | - | No | `''` | User email address for communications & login. |
| `password` | `VARCHAR` | 128 | - | No | None | PBKDF2 hashed encrypted password string. |
| `first_name` | `VARCHAR` | 150 | - | No | `''` | User given/first name. |
| `last_name` | `VARCHAR` | 150 | - | No | `''` | User surname/family name. |
| `is_active` | `BOOLEAN` | 1 byte | - | No | `TRUE` | Account active flag (`TRUE` = active, `FALSE` = deactivated). |
| `is_staff` | `BOOLEAN` | 1 byte | - | No | `FALSE` | Administrative privilege flag (`TRUE` = Admin, `FALSE` = User). |
| `is_superuser` | `BOOLEAN` | 1 byte | - | No | `FALSE` | Superuser flag with full system permissions. |
| `date_joined` | `TIMESTAMPTZ` | 8 bytes | - | No | `CURRENT_TIMESTAMP` | Registration timestamp with timezone. |
| `last_login` | `TIMESTAMPTZ` | 8 bytes | - | Yes | `NULL` | Timestamp of the most recent user login session. |

---

## 2. Module 2: Plant Knowledge & Treatment Catalog

### 2.1 Table: `vedanta_plantspecies`
- **Description**: Master catalog of plant species supported for disease detection.
- **Primary Key**: `id`

| Column Name | Data Type | Length | Key | Null | Default | Description / Business Rules |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `id` | `BIGINT` / `BIGSERIAL` | 8 bytes | **PK** | No | Auto-increment | Unique identifier for plant species. |
| `common_name` | `VARCHAR` | 150 | - | No | None | Common name of the plant (e.g. Tomato, Potato). |
| `scientific_name` | `VARCHAR` | 200 | - | Yes | `NULL` | Botanical binomial name (e.g. *Solanum lycopersicum*). |
| `category` | `VARCHAR` | 100 | - | No | `'Crop'` | Plant category (e.g. Crop, Vegetable, Fruit, Cereal). |
| `description` | `TEXT` | Variable | - | Yes | `NULL` | Detailed description of the plant species. |
| `created_at` | `TIMESTAMPTZ` | 8 bytes | - | No | `CURRENT_TIMESTAMP` | Timestamp when species entry was created. |

---

### 2.2 Table: `vedanta_disease`
- **Description**: Catalog of diseases, infections, and deficiencies associated with plant species.
- **Primary Key**: `id`
- **Foreign Key**: `species_id` references `vedanta_plantspecies(id)`

| Column Name | Data Type | Length | Key | Null | Default | Description / Business Rules |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `id` | `BIGINT` / `BIGSERIAL` | 8 bytes | **PK** | No | Auto-increment | Unique identifier for disease. |
| `species_id` | `BIGINT` | 8 bytes | **FK** | No | None | Foreign key linking disease to target plant species. |
| `disease_name` | `VARCHAR` | 200 | - | No | None | Name of disease (e.g. Early Blight, Powder Mildew). |
| `scientific_name` | `VARCHAR` | 200 | - | Yes | `NULL` | Scientific pathogen name (e.g. *Alternaria solani*). |
| `symptoms` | `TEXT` | Variable | - | No | None | Visible symptoms and disease manifestations. |
| `created_at` | `TIMESTAMPTZ` | 8 bytes | - | No | `CURRENT_TIMESTAMP` | Timestamp when disease entry was created. |

---

### 2.3 Table: `vedanta_treatment`
- **Description**: Organic, chemical, and preventive treatment guides for plant diseases.
- **Primary Key**: `id`
- **Foreign Key**: `disease_id` references `vedanta_disease(id)`

| Column Name | Data Type | Length | Key | Null | Default | Description / Business Rules |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `id` | `BIGINT` / `BIGSERIAL` | 8 bytes | **PK** | No | Auto-increment | Unique identifier for treatment guide. |
| `disease_id` | `BIGINT` | 8 bytes | **FK** | No | None | Foreign key linking treatment to specific disease. |
| `title` | `VARCHAR` | 200 | - | No | None | Short descriptive title of treatment recommendation. |

| `result_id` | `BIGINT` | 8 bytes | FK / Unique | Yes | NULL | Links AI treatment to its individual scan result; legacy records may be unlinked. |
| `response_json` | `JSONB` | Variable | - | No | `{}` | Single source for the AI treatment response. |

---

## 3. Module 3: AI Detection & Diagnostics

### 3.1 Table: `vedanta_detectionsession`
- **Description**: Tracks user upload sessions for plant leaf image or video disease analysis.
- **Primary Key**: `id`
- **Foreign Key**: `user_id` references `auth_user(id)`

| Column Name | Data Type | Length | Key | Null | Default | Description / Business Rules |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `id` | `BIGINT` / `BIGSERIAL` | 8 bytes | **PK** | No | Auto-increment | Unique scan session ID. |
| `user_id` | `INTEGER` | 4 bytes | **FK** | Yes | `NULL` | User who initiated scan (`NULL` for anonymous guests). |
| `input_type` | `VARCHAR` | 20 | - | No | `'Image'` | Type of uploaded media: `'Image'` or `'Video'`. |
| `image_path` | `VARCHAR` | 500 | - | Yes | `NULL` | Server file path or URL for uploaded leaf image. |
| `status` | `VARCHAR` | 20 | - | No | `'Completed'` | Session status: `'Pending'`, `'Completed'`, `'Failed'`. |
| `created_at` | `TIMESTAMPTZ` | 8 bytes | - | No | `CURRENT_TIMESTAMP` | Upload creation timestamp. |

---

### 3.2 Table: `vedanta_aimodel`
- **Description**: Stores versioning, architecture metadata, and accuracy scores of AI models.
- **Primary Key**: `id`

| Column Name | Data Type | Length | Key | Null | Default | Description / Business Rules |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `id` | `BIGINT` / `BIGSERIAL` | 8 bytes | **PK** | No | Auto-increment | Unique AI model version ID. |
| `model_name` | `VARCHAR` | 150 | - | No | None | Model name (e.g. Vedanta-Vision-ResNet). |
| `version` | `VARCHAR` | 50 | - | No | None | Release version string (e.g. 2.4.0). |
| `architecture` | `VARCHAR` | 150 | - | No | `'ResNet50 / ViT'` | Neural network architecture description. |
| `accuracy_score` | `DOUBLE PRECISION` | 8 bytes | - | No | `0.0` | Validation accuracy percentage (0.0 to 100.0). |
| `is_active` | `BOOLEAN` | 1 byte | - | No | `TRUE` | Flag indicating if this model is currently deployed in production. |
| `deployed_at` | `TIMESTAMPTZ` | 8 bytes | - | No | `CURRENT_TIMESTAMP` | Deployment timestamp. |

---

### 3.3 Table: `vedanta_detectionresult`
- **Description**: Stores AI model classification output, confidence score, and affected leaf area percentage.
- **Primary Key**: `id`
- **Foreign Keys**: `session_id` references `vedanta_detectionsession(id)`, `disease_id` references `vedanta_disease(id)`, `model_id` references `vedanta_aimodel(id)`

| Column Name | Data Type | Length | Key | Null | Default | Description / Business Rules |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `id` | `BIGINT` / `BIGSERIAL` | 8 bytes | **PK** | No | Auto-increment | Unique prediction result ID. |
| `session_id` | `BIGINT` | 8 bytes | **FK, UK** | No | None | One-to-one foreign key link to detection session. |
| `disease_id` | `BIGINT` | 8 bytes | **FK** | Yes | `NULL` | Foreign key linking to diagnosed disease (`NULL` if healthy). |
| `model_id` | `BIGINT` | 8 bytes | **FK** | Yes | `NULL` | Foreign key referencing AI model used for inference. |
| `severity` | `TEXT` | Variable | - | No | Empty string | Scan-specific severity description; unknown historical scans display Unknown. |
| `confidence_score` | `DOUBLE PRECISION` | 8 bytes | - | No | None | Model prediction confidence score percentage (0.0 - 100.0). |
| `affected_percentage`| `DOUBLE PRECISION` | 8 bytes | - | No | `0.0` | Estimated percentage of affected leaf surface area. |
| `detected_at` | `TIMESTAMPTZ` | 8 bytes | - | No | `CURRENT_TIMESTAMP` | Inference timestamp. |

---

### 3.4 Table: `vedanta_diagnosticreport`
- **Description**: Stores generated two-page A4 PDF diagnostic reports for disease scans.
- **Primary Key**: `id`
- **Foreign Keys**: `result_id` references `vedanta_detectionresult(id)`, `user_id` references `auth_user(id)`

| Column Name | Data Type | Length | Key | Null | Default | Description / Business Rules |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `id` | `BIGINT` / `BIGSERIAL` | 8 bytes | **PK** | No | Auto-increment | Unique diagnostic report ID. |
| `result_id` | `BIGINT` | 8 bytes | **FK, UK** | No | None | Foreign key referencing detection result. |
| `user_id` | `INTEGER` | 4 bytes | **FK** | Yes | `NULL` | Foreign key referencing owner user. |
| `generated_at` | `TIMESTAMPTZ` | 8 bytes | - | No | `CURRENT_TIMESTAMP` | PDF report generation timestamp. |
| `download_count` | `INTEGER` | 4 bytes | - | No | `0` | Number of times report was downloaded by user. |

---

### 3.5 Table: `vedanta_feedback`
- **Description**: User accuracy ratings and feedback comments for AI predictions.
- **Primary Key**: `id`
- **Foreign Keys**: `session_id` references `vedanta_detectionsession(id)`, `user_id` references `auth_user(id)`

| Column Name | Data Type | Length | Key | Null | Default | Description / Business Rules |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `id` | `BIGINT` / `BIGSERIAL` | 8 bytes | **PK** | No | Auto-increment | Unique feedback ID. |
| `session_id` | `BIGINT` | 8 bytes | **FK, UK** | No | None | Foreign key referencing evaluated scan session. |
| `user_id` | `INTEGER` | 4 bytes | **FK** | Yes | `NULL` | Foreign key referencing user submitting feedback. |
| `rating` | `SMALLINT` | 2 bytes | - | No | `5` | User star rating (1 to 5). |
| `is_accurate` | `BOOLEAN` | 1 byte | - | No | `TRUE` | Whether user agrees with AI diagnosis (`TRUE`/`FALSE`). |
| `comments` | `TEXT` | Variable | - | Yes | `NULL` | Additional user notes or expert correction remarks. |
| `submitted_at` | `TIMESTAMPTZ` | 8 bytes | - | No | `CURRENT_TIMESTAMP` | Submission timestamp. |

---

## 4. Module 4: Admin System Logs

### 4.3 Table: `vedanta_adminlog`
- **Description**: Security audit log for tracking administrator actions.
- **Primary Key**: `id`
- **Foreign Key**: `admin_user_id` references `auth_user(id)`

| Column Name | Data Type | Length | Key | Null | Default | Description / Business Rules |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `id` | `BIGINT` / `BIGSERIAL` | 8 bytes | **PK** | No | Auto-increment | Unique log entry ID. |
| `admin_user_id` | `INTEGER` | 4 bytes | **FK** | No | None | Administrator user ID who performed action. |
| `action_type` | `VARCHAR` | 150 | - | No | None | Categorized action (e.g. User Toggle, Model Retrain). |
| `details` | `TEXT` | Variable | - | No | None | Detailed audit message and payload summary. |
| `timestamp` | `TIMESTAMPTZ` | 8 bytes | - | No | `CURRENT_TIMESTAMP` | Audit log timestamp. |

---

## 5. Entity-Relationship Integrity Summary

```
                       [ auth_user ]
                             │
       ┌─────────────────────┼─────────────────────┐
       │ 1:N                 │ 1:N                 │ 1:N
       ▼                     ▼                     ▼
[ vedanta_detectionsession ]  [ vedanta_adminlog ]
       │ 1:1
       ├─────────────────────┐
       ▼                     ▼
[ vedanta_detectionresult ]  [ vedanta_feedback ]
       │ 1:1
       ▼
[ vedanta_diagnosticreport ]

[ vedanta_plantspecies ] ──1:N──> [ vedanta_disease ] ──1:N──> [ vedanta_treatment ]
```

## Database integrity

Percentages (confidence, affected area and model accuracy) are constrained to 0?100; feedback ratings to 1?5. Nonblank account emails are unique after ignoring case and surrounding spaces. Blank emails remain permitted for technical accounts.


## User privacy preferences

`vedanta_userpreferences` stores `id`, a unique `user_id` referencing `auth_user`, and `retain_images` (Boolean, default true). The privacy form saves this choice per account. Disabling it applies to future scans: diagnosis and AI treatment remain saved, while images are discarded after processing. Existing images are removed through history or account-data deletion.

Scan images live in `.private/uploads` and use authenticated `/scan-images/` URLs. Profile photos remain in browser localStorage under separate account keys.
