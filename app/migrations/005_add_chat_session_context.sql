ALTER TABLE chat_sessions
    ADD COLUMN conversation_summary TEXT NULL,
    ADD COLUMN summary_through_message_id BIGINT UNSIGNED NULL,
    ADD COLUMN pending_confirmation_id VARCHAR(64) NULL;
