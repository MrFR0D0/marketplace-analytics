-- Остатки по партиям на конец дня as_of.
-- Учитываются только продажи не позже этой даты, поэтому отчёт за прошлый период показывает остаток того времени.
SELECT
    r.id          AS receipt_id,
    r.received_on,
    r.product_id,
    p.name        AS product_name,
    r.quantity,
    r.unit_cost,
    r.quantity - COALESCE(used.quantity, 0)                 AS remaining,
    (r.quantity - COALESCE(used.quantity, 0)) * r.unit_cost AS remaining_value
FROM receipts AS r
JOIN products AS p ON p.id = r.product_id
LEFT JOIN (
    SELECT a.receipt_id, SUM(a.quantity) AS quantity
    FROM fifo_allocations AS a
    JOIN sales AS s ON s.id = a.sale_id
    WHERE s.sold_on <= :as_of
    GROUP BY a.receipt_id
) AS used ON used.receipt_id = r.id
WHERE r.received_on <= :as_of
  AND (:product_id IS NULL OR r.product_id = :product_id)
ORDER BY p.name, r.received_on, r.id
