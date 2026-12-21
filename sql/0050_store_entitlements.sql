-- palm6_store: account-level store entitlements (game-owned).
--
-- The delivery queue itself, palm6_store_deliveries, is OWNED BY THE WEB STORE:
-- palm6-web migrations/0007_store.sql, contract in docs/STORE-DESIGN.md ("Game server
-- contract"). The game reads it (platform = 'vimp' only) and may update only status,
-- attempts, claim_token, delivered_to, last_error, delivered_at, revoked_at, updated_at.
--
-- One row here per delivered purchase. An account has a SKU while any of its rows for that
-- SKU is not revoked, so refunding one of two purchases of the same SKU keeps the unlock.
-- The row is inserted in the same transaction that marks the delivery 'delivered', and
-- purchase_id is UNIQUE, so a purchase can never be granted twice. All times UTC.
CREATE TABLE IF NOT EXISTS `palm6_store_entitlements` (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    purchase_id VARCHAR(64) NOT NULL,
    account_type VARCHAR(16) NOT NULL,
    account_id VARCHAR(64) NOT NULL,
    sku VARCHAR(64) NOT NULL,
    granted_at DATETIME NOT NULL,
    revoked_at DATETIME DEFAULT NULL,
    UNIQUE KEY uq_palm6_store_entitlement_purchase (purchase_id),
    INDEX idx_palm6_store_entitlement_account (account_type, account_id, sku)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
-- NOT in palm6_dbmigrate on purpose: that resource applies migrations to the FiveM production
-- database, and the store must never run on FiveM (Cfx.re permits only Tebex there). Apply this
-- only to a VI:MP server's database, together with the web's 0007.

-- Staff resolutions of store deliveries (review / failed / stuck rows). One row per applied
-- resolution, written in the same transaction as the status change it records.
CREATE TABLE IF NOT EXISTS `palm6_store_audit` (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    purchase_id VARCHAR(64) NOT NULL,
    action VARCHAR(16) NOT NULL,
    from_status VARCHAR(20) NOT NULL,
    to_status VARCHAR(20) NOT NULL,
    staff VARCHAR(80) NOT NULL,
    note VARCHAR(255) DEFAULT NULL,
    token VARCHAR(64) NOT NULL,
    at DATETIME NOT NULL,
    UNIQUE KEY uq_palm6_store_audit_token (token),
    INDEX idx_palm6_store_audit_purchase (purchase_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
