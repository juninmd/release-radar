-- Fila de entrega: item aprovado que o Telegram recusou (ou sem Telegram configurado)
-- fica em status 'pending_delivery' e e reenviado no inicio das rodadas seguintes.
-- Reversivel: DROP COLUMN delivery_attempts, delivery_error.
ALTER TABLE release_items ADD COLUMN IF NOT EXISTS delivery_attempts INTEGER NOT NULL DEFAULT 0;
ALTER TABLE release_items ADD COLUMN IF NOT EXISTS delivery_error TEXT NOT NULL DEFAULT '';
