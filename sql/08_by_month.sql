-- 现状：按下单月份。全部订单数来自 orders_all，时效和运费来自可用订单。
WITH everything AS (
  SELECT strftime(bought_at, '%Y-%m') AS month, count(*) AS all_orders
  FROM orders_all GROUP BY 1
), usable AS (
  SELECT strftime(bought_at, '%Y-%m')      AS month,
         count(*)                          AS usable_orders,
         avg(freight)                      AS avg_freight,
         avg(kg)                           AS avg_kg,
         avg(prep_days)                    AS avg_prep_days,
         avg(transit_days)                 AS avg_transit_days,
         avg(total_days)                   AS avg_days,
         avg((total_days <= {days})::INT)  AS share_within_target,
         avg(on_time::INT)                 AS on_time_share
  FROM orders GROUP BY 1
)
SELECT * FROM everything LEFT JOIN usable USING (month) ORDER BY month;
