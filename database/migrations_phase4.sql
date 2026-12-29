USE mindcare_ai;

SET @phase4_ddl = IF(
    (SELECT COUNT(*) FROM information_schema.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE()
       AND TABLE_NAME = 'personal_models'
       AND COLUMN_NAME = 'artifact_location') = 0,
    'ALTER TABLE personal_models ADD COLUMN artifact_location VARCHAR(500) NULL',
    'SELECT 1'
);
PREPARE phase4_statement FROM @phase4_ddl;
EXECUTE phase4_statement;
DEALLOCATE PREPARE phase4_statement;

SET @phase4_ddl = IF(
    (SELECT COUNT(*) FROM information_schema.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE()
       AND TABLE_NAME = 'personal_models'
       AND COLUMN_NAME = 'artifact_signature') = 0,
    'ALTER TABLE personal_models ADD COLUMN artifact_signature CHAR(64) NULL',
    'SELECT 1'
);
PREPARE phase4_statement FROM @phase4_ddl;
EXECUTE phase4_statement;
DEALLOCATE PREPARE phase4_statement;

SET @phase4_ddl = IF(
    (SELECT COUNT(*) FROM information_schema.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE()
       AND TABLE_NAME = 'personal_models'
       AND COLUMN_NAME = 'model_status') = 0,
    'ALTER TABLE personal_models ADD COLUMN model_status VARCHAR(24) NOT NULL DEFAULT ''legacy''',
    'SELECT 1'
);
PREPARE phase4_statement FROM @phase4_ddl;
EXECUTE phase4_statement;
DEALLOCATE PREPARE phase4_statement;

UPDATE personal_models
SET is_active = FALSE
WHERE model_status = 'legacy';

SET @phase4_ddl = IF(
    (SELECT COUNT(*) FROM information_schema.STATISTICS
     WHERE TABLE_SCHEMA = DATABASE()
       AND TABLE_NAME = 'personal_models'
       AND INDEX_NAME = 'idx_models_user_status') = 0,
    'CREATE INDEX idx_models_user_status ON personal_models (user_id, model_status, is_active)',
    'SELECT 1'
);
PREPARE phase4_statement FROM @phase4_ddl;
EXECUTE phase4_statement;
DEALLOCATE PREPARE phase4_statement;

SET @phase4_ddl = IF(
    (SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
     WHERE CONSTRAINT_SCHEMA = DATABASE()
       AND TABLE_NAME = 'personal_models'
       AND CONSTRAINT_NAME = 'chk_personal_model_status') = 0,
    'ALTER TABLE personal_models ADD CONSTRAINT chk_personal_model_status CHECK (model_status IN (''legacy'', ''rejected'', ''active'', ''superseded''))',
    'SELECT 1'
);
PREPARE phase4_statement FROM @phase4_ddl;
EXECUTE phase4_statement;
DEALLOCATE PREPARE phase4_statement;

SET @phase4_ddl = IF(
    (SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
     WHERE CONSTRAINT_SCHEMA = DATABASE()
       AND TABLE_NAME = 'mood_predictions'
       AND CONSTRAINT_NAME = 'chk_prediction_mood') = 0,
    'ALTER TABLE mood_predictions ADD CONSTRAINT chk_prediction_mood CHECK (predicted_mood BETWEEN 1 AND 5)',
    'SELECT 1'
);
PREPARE phase4_statement FROM @phase4_ddl;
EXECUTE phase4_statement;
DEALLOCATE PREPARE phase4_statement;
