-- 距离和运费、运输天数的关系（全部可用订单）。
SELECT CASE WHEN km < 50 THEN 0 WHEN km < 100 THEN 50 WHEN km < 200 THEN 100
            WHEN km < 400 THEN 200 WHEN km < 700 THEN 400 WHEN km < 1000 THEN 700
            WHEN km < 1500 THEN 1000 WHEN km < 2000 THEN 1500 ELSE 2000 END   AS km_from,
       count(*)              AS orders,
       median(freight)       AS median_freight,
       avg(freight)          AS avg_freight,
       median(transit_days)  AS median_transit_days,
       avg(transit_days)     AS avg_transit_days
FROM orders
GROUP BY 1
ORDER BY 1;
