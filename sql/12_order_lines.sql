-- 一段时间里的订单明细：谁在什么时候买了哪种商品几件。
-- 用全部订单，也包括后来取消的和不能用来算天数的，因为下单时仓库都要给它们备货。
SELECT o.order_id,
       o.bought_at,
       c.state,
       i.product_id,
       count(*)  AS units
FROM raw_orders o
JOIN raw_customers c USING (customer_id)
JOIN raw_items i USING (order_id)
WHERE o.bought_at >= CAST('{first}' AS TIMESTAMP)
  AND o.bought_at <  CAST('{end}' AS TIMESTAMP)
GROUP BY 1, 2, 3, 4
ORDER BY o.bought_at, o.order_id, i.product_id;
