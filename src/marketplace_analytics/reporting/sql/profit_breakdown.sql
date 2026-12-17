-- Прибыль по каждой паре «товар + площадка» за период.
-- Строки этого отчёта складываются в итоги по товарам, по площадкам и по компании в целом.
-- Представление sale_profit (одна строка = одна продажа) определяет прибыль в единственном месте.
SELECT
    product_id,
    product_name,
    marketplace_code,
    marketplace_name,
    COUNT(*)         AS sales_count,
    SUM(quantity)    AS quantity,
    SUM(revenue)     AS revenue,
    SUM(cost)        AS cost,
    SUM(commission)  AS commission,
    SUM(logistics)   AS logistics,
    SUM(advertising) AS advertising,
    SUM(profit)      AS profit
FROM sale_profit
WHERE sold_on BETWEEN :date_from AND :date_to
  AND (:product_id IS NULL OR product_id = :product_id)
  AND (:marketplace_code IS NULL OR marketplace_code = :marketplace_code)
GROUP BY product_id, product_name, marketplace_code, marketplace_name
ORDER BY profit DESC, product_name, marketplace_name
