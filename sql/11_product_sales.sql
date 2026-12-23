-- 决策日以前 90 天里，每种商品卖了几件、平均售价多少。
SELECT i.product_id,
       count(*)      AS units,
       avg(i.price)  AS price
FROM raw_items i
JOIN raw_orders o USING (order_id)
WHERE o.bought_at >= CAST('{decision_day}' AS TIMESTAMP) - INTERVAL 90 DAY
  AND o.bought_at <  CAST('{decision_day}' AS TIMESTAMP)
GROUP BY 1
ORDER BY units DESC, product_id;
