-- Vendored for the lab only: palm6-web preview/gta6-redesign-1221 @ 28a7fbe4c16cfd202e16acae0d6e86e8de16e730
-- (migrations/0007_store.sql). The web owns it; store_lab.py loads only palm6_store_deliveries from it.
-- 0007_store.sql
-- Palm6 store for the VI:MP server. Design and rules: docs/STORE-DESIGN.md.
-- NOT applied anywhere yet. All times are UTC and written by the app.
--
-- orders          web only   what an account bought and what happened to the money
-- payment_events  web only   one row per provider event, so a repeat does nothing
-- deliveries      shared     the web inserts, the game server delivers

CREATE TABLE IF NOT EXISTS `palm6_store_orders` (
  `order_id`       VARCHAR(40)  NOT NULL,
  `discord_id`     VARCHAR(32)  NOT NULL,
  `platform`       VARCHAR(16)  NOT NULL,
  `package`        VARCHAR(64)  NOT NULL,          -- catalog slug
  `package_name`   VARCHAR(100) NOT NULL,          -- name when ordered
  `delivers`       VARCHAR(255) NOT NULL,          -- comma-separated skus when ordered
  `amount_cents`   INT UNSIGNED NOT NULL,
  `currency`       CHAR(3)      NOT NULL,
  -- created, paid, refunded, disputed, review
  `status`         VARCHAR(20)  NOT NULL DEFAULT 'created',
  `provider`       VARCHAR(16)  NULL,
  `provider_payment_id` VARCHAR(191) NULL,
  `review_reason`  VARCHAR(191) NULL,
  `created_at`     DATETIME     NOT NULL,
  `updated_at`     DATETIME     NOT NULL,
  `paid_at`        DATETIME     NULL,
  PRIMARY KEY (`order_id`),
  UNIQUE KEY `uq_store_payment` (`provider`, `provider_payment_id`),
  KEY `idx_store_order_account` (`discord_id`, `created_at`),
  KEY `idx_store_order_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `palm6_store_payment_events` (
  `id`          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `provider`    VARCHAR(16)  NOT NULL,
  `event_id`    VARCHAR(191) NOT NULL,
  `order_id`    VARCHAR(40)  NOT NULL,
  `kind`        VARCHAR(24)  NOT NULL,
  `amount_cents` INT UNSIGNED NOT NULL,
  `currency`    CHAR(3)      NOT NULL,
  `received_at` DATETIME     NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_store_event` (`provider`, `event_id`),
  KEY `idx_store_event_order` (`order_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `palm6_store_deliveries` (
  `id`            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `purchase_id`   VARCHAR(64)  NOT NULL,           -- "<order_id>:<sku>"
  `order_id`      VARCHAR(40)  NOT NULL,
  `platform`      VARCHAR(16)  NOT NULL,           -- the game reads only its own
  `account_type`  VARCHAR(16)  NOT NULL DEFAULT 'discord',
  `account_id`    VARCHAR(64)  NOT NULL,
  `citizenid`     VARCHAR(64)  NULL,               -- always NULL in v1
  `sku`           VARCHAR(64)  NOT NULL,
  `qty`           INT          NOT NULL DEFAULT 1,
  -- web writes, 0 to 1 only
  `refund_requested`    TINYINT(1)  NOT NULL DEFAULT 0,
  `refund_reason`       VARCHAR(32) NULL,
  `refund_requested_at` DATETIME    NULL,
  -- game writes: pending, delivering, delivered, cancelled, revoked,
  -- revoke_short, review, failed
  `status`        VARCHAR(20)  NOT NULL DEFAULT 'pending',
  `attempts`      INT          NOT NULL DEFAULT 0,
  `claim_token`   VARCHAR(64)  NULL,
  `delivered_to`  VARCHAR(64)  NULL,
  `last_error`    VARCHAR(255) NULL,
  `delivered_at`  DATETIME     NULL,
  `revoked_at`    DATETIME     NULL,
  `updated_at`    DATETIME     NOT NULL,
  `created_at`    DATETIME     NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_store_purchase` (`purchase_id`),
  KEY `idx_store_queue` (`platform`, `status`, `refund_requested`),
  KEY `idx_store_delivery_account` (`account_type`, `account_id`, `sku`),
  KEY `idx_store_delivery_order` (`order_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
