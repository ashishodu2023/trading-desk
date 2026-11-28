-- Instrument halt flag. Runtime also applies this in database/session.py.

ALTER TABLE instruments ADD COLUMN IF NOT EXISTS trading_status VARCHAR(16) DEFAULT 'open';
