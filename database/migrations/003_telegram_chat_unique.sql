-- One row per Telegram chat target.
CREATE UNIQUE INDEX IF NOT EXISTS idx_tg_chat_unique ON telegram_accounts(chat_id);
