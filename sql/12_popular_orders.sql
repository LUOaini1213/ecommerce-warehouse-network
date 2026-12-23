-- 哪些订单里的商品全部是畅销品。每月初更新一次清单：
-- 过去 90 天卖出至少 {min_units} 件的商品才算畅销品，只用当时已经知道的销量。
WITH months AS (
  SELECT DISTINCT date_trunc('month', bought_at) AS month_start FROM raw_orders WHERE bought_at IS NOT NULL
), popular AS (
  SELECT m.month_start, i.product_id
  FROM months m
  JOIN raw_orders o ON o.bought_at >= m.month_start - INTERVAL 90 DAY AND o.bought_at < m.month_start
  JOIN raw_items i USING (order_id)
  GROUP BY 1, 2
  HAVING count(*) >= {min_units}
)
SELECT o.order_id,
       bool_and(p.product_id IS NOT NULL) AS popular
FROM raw_orders o
JOIN raw_items i USING (order_id)
LEFT JOIN popular p
       ON p.month_start = date_trunc('month', o.bought_at) AND p.product_id = i.product_id
GROUP BY 1;
