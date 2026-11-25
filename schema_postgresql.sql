-- ====================================================================
-- Vedanta.ai Plant Disease Detection Platform
-- Complete PostgreSQL Database Schema & Initial Data Script
-- Database Engine: PostgreSQL 12+
-- ====================================================================

-- 1. Create Database (Run as superuser postgres)
-- CREATE DATABASE plant_disease_db WITH OWNER = postgres ENCODING = 'UTF8';
-- \c plant_disease_db;

-- Enable UUID Extension if needed
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- --------------------------------------------------------------------
-- Table: auth_user (Django Core User Account Table)
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS auth_user (
    id SERIAL PRIMARY KEY,
    password VARCHAR(128) NOT NULL,
    last_login TIMESTAMPTZ NULL,
    is_superuser BOOLEAN NOT NULL DEFAULT FALSE,
    username VARCHAR(150) UNIQUE NOT NULL,
    first_name VARCHAR(150) NOT NULL DEFAULT '',
    last_name VARCHAR(150) NOT NULL DEFAULT '',
    email VARCHAR(254) NOT NULL DEFAULT '',
    is_staff BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    date_joined TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_auth_user_username ON auth_user(username);
CREATE UNIQUE INDEX IF NOT EXISTS auth_user_unique_login_email ON auth_user (LOWER(TRIM(email))) WHERE email <> '';

-- --------------------------------------------------------------------
-- Table: vedanta_plantspecies (Plant Catalog)
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vedanta_plantspecies (
    id BIGSERIAL PRIMARY KEY,
    common_name VARCHAR(150) NOT NULL,
    scientific_name VARCHAR(200) NULL,
    category VARCHAR(100) NOT NULL DEFAULT 'Crop',
    description TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_plantspecies_category ON vedanta_plantspecies(category);

-- --------------------------------------------------------------------
-- Table: vedanta_disease (Plant Disease Catalog)
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vedanta_disease (
    id BIGSERIAL PRIMARY KEY,
    species_id BIGINT NOT NULL REFERENCES vedanta_plantspecies(id) ON DELETE CASCADE,
    disease_name VARCHAR(200) NOT NULL,
    scientific_name VARCHAR(200) NULL,
    symptoms TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_disease_species ON vedanta_disease(species_id);

-- --------------------------------------------------------------------
-- Table: vedanta_detectionsession (Scan Upload Session)
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vedanta_detectionsession (
    id BIGSERIAL PRIMARY KEY,
    user_id INT NULL REFERENCES auth_user(id) ON DELETE SET NULL,
    input_type VARCHAR(20) NOT NULL DEFAULT 'Image',
    image_path VARCHAR(500) NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'Completed',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_session_user ON vedanta_detectionsession(user_id);
CREATE INDEX IF NOT EXISTS idx_session_created ON vedanta_detectionsession(created_at DESC);

-- --------------------------------------------------------------------
-- Table: vedanta_aimodel (AI Computer Vision Models)
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vedanta_aimodel (
    id BIGSERIAL PRIMARY KEY,
    model_name VARCHAR(150) NOT NULL,
    version VARCHAR(50) NOT NULL,
    architecture VARCHAR(150) NOT NULL DEFAULT 'ResNet50 / Vision Transformer',
    accuracy_score DOUBLE PRECISION NOT NULL DEFAULT 0.0 CHECK (accuracy_score BETWEEN 0 AND 100),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    deployed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- --------------------------------------------------------------------
-- Table: vedanta_detectionresult (AI Inference Predictions)
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vedanta_detectionresult (
    id BIGSERIAL PRIMARY KEY,
    session_id BIGINT UNIQUE NOT NULL REFERENCES vedanta_detectionsession(id) ON DELETE CASCADE,
    disease_id BIGINT NULL REFERENCES vedanta_disease(id) ON DELETE SET NULL,
    model_id BIGINT NULL REFERENCES vedanta_aimodel(id) ON DELETE SET NULL,
    severity TEXT NOT NULL DEFAULT '',
    confidence_score DOUBLE PRECISION NOT NULL CHECK (confidence_score BETWEEN 0 AND 100),
    affected_percentage DOUBLE PRECISION NOT NULL DEFAULT 0.0 CHECK (affected_percentage BETWEEN 0 AND 100),
    analysis_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    detected_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_result_disease ON vedanta_detectionresult(disease_id);

CREATE TABLE IF NOT EXISTS vedanta_treatment (
    id BIGSERIAL PRIMARY KEY,
    result_id BIGINT UNIQUE NULL REFERENCES vedanta_detectionresult(id) ON DELETE CASCADE,
    disease_id BIGINT NOT NULL REFERENCES vedanta_disease(id) ON DELETE CASCADE,
    title VARCHAR(200) NOT NULL,
    response_json JSONB NOT NULL DEFAULT '{}'::jsonb
);


-- --------------------------------------------------------------------
-- Table: vedanta_diagnosticreport (Exported PDF Reports)
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vedanta_diagnosticreport (
    id BIGSERIAL PRIMARY KEY,
    result_id BIGINT UNIQUE NOT NULL REFERENCES vedanta_detectionresult(id) ON DELETE CASCADE,
    user_id INT NULL REFERENCES auth_user(id) ON DELETE SET NULL,
    generated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    download_count INT NOT NULL DEFAULT 0
);

-- --------------------------------------------------------------------
-- Table: vedanta_feedback (User Rating & Accuracy Feedback)
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vedanta_feedback (
    id BIGSERIAL PRIMARY KEY,
    session_id BIGINT UNIQUE NOT NULL REFERENCES vedanta_detectionsession(id) ON DELETE CASCADE,
    user_id INT NULL REFERENCES auth_user(id) ON DELETE SET NULL,
    rating SMALLINT NOT NULL DEFAULT 5 CHECK (rating BETWEEN 1 AND 5),
    is_accurate BOOLEAN NOT NULL DEFAULT TRUE,
    comments TEXT NULL,
    submitted_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- --------------------------------------------------------------------
-- Table: vedanta_adminlog (Audit Logs)
-- --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vedanta_adminlog (
    id BIGSERIAL PRIMARY KEY,
    admin_user_id INT NOT NULL REFERENCES auth_user(id) ON DELETE CASCADE,
    action_type VARCHAR(150) NOT NULL,
    details TEXT NOT NULL,
    timestamp TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- ====================================================================
-- SEED INITIAL DEMO DATA
-- ====================================================================

-- 1. Insert Demo Admin & User
INSERT INTO auth_user (username, email, password, is_staff, is_superuser, is_active, first_name, last_name)
VALUES 
('admin@vedanta.ai', 'admin@vedanta.ai', 'pbkdf2_sha256$600000$demo$hash', TRUE, TRUE, TRUE, 'Vedanta', 'Admin'),
('user@vedanta.ai', 'user@vedanta.ai', 'pbkdf2_sha256$600000$demo$hash', FALSE, FALSE, TRUE, 'Farmer', 'User')
ON CONFLICT (username) DO NOTHING;

-- 2. Insert Plant Species
INSERT INTO vedanta_plantspecies (common_name, scientific_name, category, description)
VALUES 
('Tomato', 'Solanum lycopersicum', 'Vegetable', 'Solanaceous crop widely cultivated for edible fruits.'),
('Potato', 'Solanum tuberosum', 'Tuber Crop', 'Starchy root vegetable susceptible to early and late blight.'),
('Corn (Maize)', 'Zea mays', 'Cereal Grain', 'Major cereal grain cultivated globally.')
ON CONFLICT DO NOTHING;

-- 3. Insert Common Diseases
VALUES 
(1, 'Tomato Early Blight', 'Alternaria solani', 'Dark concentric rings on lower leaves, yellowing halos.', 'Moderate'),
(1, 'Tomato Late Blight', 'Phytophthora infestans', 'Large water-soaked lesions, dark grey fuzzy mold on underside.', 'Critical'),
(2, 'Potato Late Blight', 'Phytophthora infestans', 'Blackened stems and foliage decay in humid weather.', 'High')
ON CONFLICT DO NOTHING;

-- 4. Insert AI Models
INSERT INTO vedanta_aimodel (model_name, version, architecture, accuracy_score, is_active)
VALUES 
('Vedanta-Vision-ResNet', '2.4.0', 'ResNet50 + Attention Head', 98.4, TRUE),
('Vedanta-Vision-ViT', '1.1.0', 'Vision Transformer (ViT-B/16)', 99.1, TRUE)
ON CONFLICT DO NOTHING;

COMMIT;


-- Per-account privacy preferences; schema changes are managed by Django migrations.
CREATE TABLE IF NOT EXISTS vedanta_userpreferences (
    id BIGSERIAL PRIMARY KEY,
    user_id INT UNIQUE NOT NULL REFERENCES auth_user(id) ON DELETE CASCADE,
    retain_images BOOLEAN NOT NULL DEFAULT TRUE
);
