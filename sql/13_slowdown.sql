-- 真实发生过的一次变慢：2018 年 2 月到 3 月 20 日交给承运商的包裹，
-- 和 2017 年 6 到 10 月相比，各距离段的平均运输天数是几倍。
WITH parcels AS (
  SELECT CASE WHEN km < 100 THEN 0 WHEN km < 300 THEN 100 WHEN km < 700 THEN 300
              WHEN km < 1500 THEN 700 ELSE 1500 END AS km_from,
         transit_days,
         handed_at >= '2018-02-01' AND handed_at < '2018-03-21' AS slow,
         handed_at >= '2017-06-01' AND handed_at < '2017-11-01' AS normal
  FROM orders
)
SELECT km_from,
       count(*) FILTER (WHERE normal)                                AS normal_orders,
       count(*) FILTER (WHERE slow)                                  AS slow_orders,
       avg(transit_days) FILTER (WHERE normal)                       AS normal_days,
       avg(transit_days) FILTER (WHERE slow)                         AS slow_days,
       avg(transit_days) FILTER (WHERE slow)
         / avg(transit_days) FILTER (WHERE normal)                   AS times
FROM parcels
WHERE slow OR normal
GROUP BY 1
ORDER BY 1;
