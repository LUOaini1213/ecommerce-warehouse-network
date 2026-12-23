-- 数据质量记录：每个原因丢掉多少订单。
SELECT coalesce(drop_reason, '保留')             AS reason,
       count(*)                                   AS orders,
       count(*) * 1.0 / sum(count(*)) OVER ()     AS share
FROM orders_all
GROUP BY 1
ORDER BY (reason = '保留') DESC, orders DESC, reason;
