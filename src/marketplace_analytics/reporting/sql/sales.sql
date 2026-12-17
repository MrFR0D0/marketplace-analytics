-- Продажи за период с расчётом прибыли по каждой.
SELECT
    sale_id,
    sold_on,
    product_id,
    product_name,
    marketplace_code,
    marketplace_name,
    external_id,
    quantity,
    unit_price,
    revenue,
    cost,
    commission,
    logistics,
    advertising,
    profit
FROM sale_profit
WHERE sold_on BETWEEN :date_from AND :date_to
  AND (:product_id IS NULL OR product_id = :product_id)
  AND (:marketplace_code IS NULL OR marketplace_code = :marketplace_code)
  AND (:sale_id IS NULL OR sale_id = :sale_id)
ORDER BY sold_on DESC, sale_id DESC
