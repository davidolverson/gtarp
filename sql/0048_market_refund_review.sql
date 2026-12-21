-- 0048: palm6_market refund review.
-- A refine whose grant fails gives the consumed raw goods back. If that refund cannot be delivered
-- either (no free slot, over weight), the market writes a row here instead of losing the items
-- silently. Staff resolve each row (re-grant or record why not) and set resolved_by.
CREATE TABLE IF NOT EXISTS palm6_market_refund_review (
    id          INT          NOT NULL AUTO_INCREMENT PRIMARY KEY,
    citizenid   VARCHAR(64)  NOT NULL,
    item        VARCHAR(64)  NOT NULL,
    qty         INT          NOT NULL,
    reason      VARCHAR(128) NOT NULL,
    ts          BIGINT       NOT NULL,
    resolved_by VARCHAR(64)  NULL,
    INDEX idx_palm6_market_refund_review_open (resolved_by)
);
