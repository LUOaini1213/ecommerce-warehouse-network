-- 每州每周的订单数（全部订单，下单时就知道）。一周从周一开始。
SELECT CAST(date_trunc('week', o.bought_at) AS DATE)  AS week,
       c.state,
       count(*)                                       AS orders
FROM raw_orders o
JOIN raw_customers c USING (customer_id)
GROUP BY 1, 2
ORDER BY 1, 2;
