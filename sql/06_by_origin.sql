-- 现状：按发货州。
SELECT from_state                                 AS state,
       count(*)                                   AS orders,
       count(*) * 1.0 / sum(count(*)) OVER ()     AS order_share,
       avg(km)                                    AS avg_km,
       avg(freight)                               AS avg_freight,
       avg(prep_days)                             AS avg_prep_days,
       avg(transit_days)                          AS avg_transit_days,
       avg(total_days)                            AS avg_days,
       avg(on_time::INT)                          AS on_time_share
FROM orders
GROUP BY 1
ORDER BY orders DESC, state;
