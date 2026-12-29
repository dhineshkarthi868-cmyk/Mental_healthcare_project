CREATE DATABASE IF NOT EXISTS mindcare_ai
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE mindcare_ai;

CREATE TABLE IF NOT EXISTS users (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    full_name VARCHAR(120) NOT NULL,
    email VARCHAR(255) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    is_verified BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_users_email (email)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS email_verifications (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NOT NULL,
    otp_hash CHAR(64) NOT NULL,
    expires_at TIMESTAMP NOT NULL,
    attempts TINYINT UNSIGNED NOT NULL DEFAULT 0,
    last_sent_at TIMESTAMP NULL,
    verified_at TIMESTAMP NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_verifications_user (user_id),
    CONSTRAINT fk_verifications_user
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS daily_checkins (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NOT NULL,
    checkin_date DATE NOT NULL,
    mood_rating TINYINT UNSIGNED NULL,
    sleep_hours DECIMAL(4,2) NULL,
    work_hours DECIMAL(4,2) NULL,
    social_hours DECIMAL(4,2) NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_checkin_user_date (user_id, checkin_date),
    CONSTRAINT fk_checkins_user
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT chk_mood_rating CHECK (mood_rating IS NULL OR mood_rating BETWEEN 1 AND 5),
    CONSTRAINT chk_sleep_hours CHECK (sleep_hours IS NULL OR (sleep_hours >= 0 AND sleep_hours <= 24)),
    CONSTRAINT chk_work_hours CHECK (work_hours IS NULL OR (work_hours >= 0 AND work_hours <= 24)),
    CONSTRAINT chk_social_hours CHECK (social_hours IS NULL OR (social_hours >= 0 AND social_hours <= 24)),
    INDEX idx_checkins_user_date (user_id, checkin_date)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS personal_models (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NOT NULL,
    model_name VARCHAR(100) NOT NULL,
    model_version VARCHAR(50) NOT NULL,
    training_records INT UNSIGNED NOT NULL,
    evaluation_metrics JSON NOT NULL,
    artifact_location VARCHAR(500) NULL,
    artifact_signature CHAR(64) NULL,
    model_status VARCHAR(24) NOT NULL DEFAULT 'legacy',
    trained_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    is_active BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (id),
    CONSTRAINT fk_models_user
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT chk_personal_model_status CHECK (
        model_status IN ('legacy', 'rejected', 'active', 'superseded')
    ),
    INDEX idx_models_user_active (user_id, is_active),
    INDEX idx_models_user_status (user_id, model_status, is_active)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS mood_predictions (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NOT NULL,
    target_date DATE NOT NULL,
    predicted_mood DECIMAL(5,3) NOT NULL,
    model_id BIGINT UNSIGNED NULL,
    prediction_created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_prediction_user_target (user_id, target_date),
    CONSTRAINT fk_predictions_user
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_predictions_model
        FOREIGN KEY (model_id) REFERENCES personal_models(id) ON DELETE SET NULL,
    CONSTRAINT chk_prediction_mood CHECK (predicted_mood BETWEEN 1 AND 5),
    INDEX idx_predictions_user_target (user_id, target_date)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS reminder_logs (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NOT NULL,
    reminder_type VARCHAR(20) NOT NULL,
    reminder_date DATE NOT NULL,
    status VARCHAR(20) NOT NULL,
    sent_at TIMESTAMP NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_reminder_user_type_date (user_id, reminder_type, reminder_date),
    CONSTRAINT fk_reminders_user
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS user_notification_preferences (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NOT NULL,
    email_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    sms_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    phone_number VARCHAR(32) NULL,
    phone_verified BOOLEAN NOT NULL DEFAULT FALSE,
    sms_consent BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_notification_user (user_id),
    CONSTRAINT fk_preferences_user
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS password_reset_tokens (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NOT NULL,
    token_hash CHAR(64) NOT NULL,
    expires_at TIMESTAMP NOT NULL,
    used_at TIMESTAMP NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_reset_token_hash (token_hash),
    CONSTRAINT fk_reset_tokens_user
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_reset_tokens_user_expires (user_id, expires_at)
) ENGINE=InnoDB;
