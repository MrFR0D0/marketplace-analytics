-- Из каких поступлений FIFO взял себестоимость продаж за период.
SELECT
    a.sale_id,
    a.receipt_id,
    r.received_on,
    a.quantity,
    r.unit_cost,
    a.quantity * r.unit_cost AS cost
FROM fifo_allocations AS a
JOIN receipts AS r ON r.id = a.receipt_id
JOIN sales AS s ON s.id = a.sale_id
WHERE s.sold_on BETWEEN :date_from AND :date_to
  AND (:product_id IS NULL OR s.product_id = :product_id)
  AND (:marketplace_code IS NULL OR s.marketplace_code = :marketplace_code)
  AND (:sale_id IS NULL OR s.id = :sale_id)
ORDER BY a.sale_id, r.received_on, r.id
