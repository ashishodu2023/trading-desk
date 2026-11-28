-- Hot-path indexes for proposal/order/quote lookups under lean desk polls.

CREATE INDEX IF NOT EXISTS ix_market_quotes_instrument_as_of
    ON market_quotes (instrument_id, as_of DESC);

CREATE INDEX IF NOT EXISTS ix_market_bars_instrument_time
    ON market_bars (instrument_id, bar_time);

CREATE INDEX IF NOT EXISTS ix_trade_proposals_status_expires
    ON trade_proposals (status, expires_at);

CREATE INDEX IF NOT EXISTS ix_orders_account_status
    ON orders (account_id, status);

CREATE INDEX IF NOT EXISTS ix_signals_account_created
    ON signals (account_id, created_at DESC);

CREATE INDEX IF NOT EXISTS ix_approvals_proposal_created
    ON approvals (proposal_id, created_at DESC);
