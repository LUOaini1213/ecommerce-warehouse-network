-- {day} 以前 90 天里，每种商品卖了几件、平均售价多少、多重、谁在卖、从哪个州发货、坐标在哪里（几个卖家的平均）。
-- 绝大多数商品只有一个卖家；有几个的，取卖得最多的卖家和州，一样多就取字母靠前的。
SELECT i.product_id,
       count(*)                                    AS units,
       avg(i.price)                                AS price,
       max(p.kg)                                   AS kg,
       mode(i.seller_id ORDER BY i.seller_id)      AS seller_id,
       mode(s.state ORDER BY s.state)              AS seller_state,
       avg(z.lat)                                  AS lat,
       avg(z.lng)                                  AS lng
FROM raw_items i
JOIN raw_orders o USING (order_id)
LEFT JOIN raw_products p USING (product_id)
LEFT JOIN raw_sellers s USING (seller_id)
LEFT JOIN zip_points z ON z.zip = s.zip
WHERE o.bought_at >= CAST('{day}' AS TIMESTAMP) - INTERVAL 90 DAY
  AND o.bought_at <  CAST('{day}' AS TIMESTAMP)
GROUP BY 1
ORDER BY units DESC, product_id;
