-- 一个订单一行，并写明这一单能不能用于计算；不能用的写第一条原因。
CREATE OR REPLACE TABLE order_items_sum AS
SELECT i.order_id,
       count(*)                                                     AS items,
       count(DISTINCT i.seller_id)                                  AS sellers,
       min(i.seller_id)                                             AS seller_id,
       sum(i.price)                                                 AS price,
       sum(i.freight)                                               AS freight,
       sum(p.kg)                                                    AS kg,
       sum(p.litres)                                                AS litres,
       bool_or(p.kg IS NULL OR p.kg <= 0 OR p.litres IS NULL)       AS size_missing
FROM raw_items i
LEFT JOIN raw_products p USING (product_id)
GROUP BY i.order_id;

CREATE OR REPLACE TABLE orders_all AS
SELECT o.order_id,
       o.status,
       o.bought_at, o.paid_at, o.handed_at, o.delivered_at, o.promised_at,
       c.state                                         AS to_state,
       s.state                                         AS from_state,
       zc.lat AS to_lat, zc.lng AS to_lng,
       zs.lat AS from_lat, zs.lng AS from_lng,
       i.items, i.price, i.freight, i.kg, i.litres,
       distance_km(zs.lat, zs.lng, zc.lat, zc.lng)     AS km,
       CASE
         WHEN o.status <> 'delivered'                                    THEN '没有送达（取消、在途等）'
         WHEN i.order_id IS NULL                                         THEN '没有商品明细'
         WHEN i.sellers > 1                                              THEN '一单由多个卖家发货，分不清签收的是哪一包'
         WHEN o.bought_at IS NULL OR o.paid_at IS NULL
              OR o.handed_at IS NULL OR o.delivered_at IS NULL           THEN '缺少付款、交货或签收时间'
         WHEN o.handed_at < o.bought_at OR o.delivered_at <= o.handed_at THEN '时间先后顺序不对'
         WHEN zc.zip IS NULL OR zs.zip IS NULL                           THEN '邮编查不到坐标'
         WHEN zs.state <> s.state OR zc.state <> c.state                 THEN '登记的州和邮编所在的州不一致'
         WHEN i.size_missing                                             THEN '商品缺重量或尺寸'
         WHEN i.freight <= 0                                             THEN '运费为 0（包邮活动），看不出真实费用'
       END                                             AS drop_reason
FROM raw_orders o
LEFT JOIN order_items_sum i USING (order_id)
LEFT JOIN raw_customers c USING (customer_id)
LEFT JOIN raw_sellers s USING (seller_id)
LEFT JOIN zip_points zc ON zc.zip = c.zip
LEFT JOIN zip_points zs ON zs.zip = s.zip;

-- 可用的订单。时间拆成三段：等付款确认、卖家备货、运输。
-- 少数订单的交货时间早于付款确认，这时备货时间记为 0。
CREATE OR REPLACE TABLE orders AS
SELECT order_id, bought_at, handed_at, delivered_at,
       to_state, from_state, to_lat, to_lng, from_lat, from_lng,
       items, price, freight, kg, litres, km,
       date_diff('second', bought_at, least(paid_at, handed_at)) / 86400.0   AS pay_days,
       date_diff('second', least(paid_at, handed_at), handed_at) / 86400.0   AS prep_days,
       date_diff('second', handed_at, delivered_at) / 86400.0                AS transit_days,
       date_diff('second', bought_at, delivered_at) / 86400.0                AS total_days,
       CAST(delivered_at AS DATE) <= CAST(promised_at AS DATE)               AS on_time,
       date_diff('day', CAST(bought_at AS DATE), CAST(promised_at AS DATE))  AS promised_days
FROM orders_all
WHERE drop_reason IS NULL
ORDER BY bought_at, order_id;
