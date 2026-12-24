-- 哪些订单里的商品全部是畅销品，这些商品主要从哪个州发货。每月初换一次清单，清单提前 {days_ahead} 天定好：
-- 定清单以前 90 天卖出至少 {min_units} 件的商品才算畅销品，只用当时已经知道的销量。
WITH months AS (
  SELECT DISTINCT date_trunc('month', bought_at)                                     AS month_start,
                  date_trunc('month', bought_at) - INTERVAL {days_ahead} DAY         AS fixed_on
  FROM raw_orders WHERE bought_at IS NOT NULL
), popular AS (
  SELECT m.month_start, i.product_id, mode(s.state ORDER BY s.state) AS seller_state
  FROM months m
  JOIN raw_orders o ON o.bought_at >= m.fixed_on - INTERVAL 90 DAY AND o.bought_at < m.fixed_on
  JOIN raw_items i USING (order_id)
  LEFT JOIN raw_sellers s USING (seller_id)
  GROUP BY 1, 2
  HAVING count(*) >= {min_units}
)
SELECT o.order_id,
       bool_and(p.product_id IS NOT NULL)  AS popular,
       min(p.seller_state)                 AS seller_state,
       max(p.seller_state)                 AS other_seller_state
FROM raw_orders o
JOIN raw_items i USING (order_id)
LEFT JOIN popular p
       ON p.month_start = date_trunc('month', o.bought_at) AND p.product_id = i.product_id
GROUP BY 1;
