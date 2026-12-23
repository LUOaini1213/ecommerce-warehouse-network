-- 现状：按线路（发货州 → 收货州）。
SELECT from_state, to_state,
       count(*)                          AS orders,
       avg(km)                           AS avg_km,
       avg(freight)                      AS avg_freight,
       median(freight)                   AS median_freight,
       avg(transit_days)                 AS avg_transit_days,
       median(transit_days)              AS median_transit_days,
       avg(total_days)                   AS avg_days,
       avg((total_days <= {days})::INT)  AS share_within_target,
       avg(on_time::INT)                 AS on_time_share
FROM orders
GROUP BY 1, 2
ORDER BY orders DESC, from_state, to_state;
