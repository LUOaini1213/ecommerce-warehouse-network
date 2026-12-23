-- 现状：按收货州。
SELECT to_state                                   AS state,
       count(*)                                   AS orders,
       count(*) * 1.0 / sum(count(*)) OVER ()     AS order_share,
       avg(km)                                    AS avg_km,
       avg(freight)                               AS avg_freight,
       avg(total_days)                            AS avg_days,
       median(total_days)                         AS median_days,
       avg((total_days <= {days})::INT)           AS share_within_target,
       avg(on_time::INT)                          AS on_time_share,
       avg((from_state = to_state)::INT)          AS same_state_share
FROM orders
GROUP BY 1
ORDER BY orders DESC, state;
