-- palm6_robbery: durable robbery incidents.
-- One row per started robbery. Its status moves only through conditional UPDATEs
-- (WHERE status IN (...)), so the first claim wins and every later one sees 0 rows:
--   active -> paid           the robber held the spot and escaped (payout claimed)
--   active -> cancelled      the robber cancelled
--   active -> abandoned      the robber disconnected (no payout; police can still arrest)
--   active -> expired        the server restarted mid-robbery (no payout; police can still arrest)
--   active|abandoned|expired -> arrested   an on-duty officer booked the suspect first
--   paid -> payout_failed    the cash credit returned false (staff review; reward recorded)
--   paid -> payout_unknown   the cash credit threw (staff review; may or may not have landed)
-- case_id links the palm6_evidence case opened at dispatch (incident_key 'robbery:<id>').
CREATE TABLE IF NOT EXISTS `palm6_robbery_incidents` (
    id INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    site INT UNSIGNED NOT NULL,
    citizenid VARCHAR(64) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'active',
    started_at BIGINT NOT NULL,
    hold_until BIGINT NOT NULL,
    reward INT UNSIGNED DEFAULT NULL,
    case_id INT UNSIGNED DEFAULT NULL,
    resolved_by VARCHAR(64) DEFAULT NULL,
    booking_id INT UNSIGNED DEFAULT NULL,
    resolved_at BIGINT DEFAULT NULL,
    INDEX idx_palm6_robbery_citizen_status (citizenid, status),
    INDEX idx_palm6_robbery_site (site, started_at),
    INDEX idx_palm6_robbery_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
