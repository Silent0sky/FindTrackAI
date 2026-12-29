-- Add direct family Telegram chat ID for consented case notifications.
ALTER TABLE missing_persons ADD COLUMN family_telegram_chat_id TEXT NOT NULL DEFAULT '';
