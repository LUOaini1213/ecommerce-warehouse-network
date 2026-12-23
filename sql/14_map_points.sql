-- 地图底图：把邮编坐标归到 0.4 度见方的小格，每格只留中心点和所在的州。
-- 只用公开的邮编坐标，不含任何订单或客户信息。
-- 四周至少有 2 格属于别的州、却没有一格同州的，多半是坐标登记错了，不画。
WITH cells AS (
  SELECT floor(lat / 0.4) AS y, floor(lng / 0.4) AS x, mode(state ORDER BY state) AS state
  FROM zip_points
  GROUP BY 1, 2
)
SELECT round(c.y * 0.4 + 0.2, 1)  AS lat,
       round(c.x * 0.4 + 0.2, 1)  AS lng,
       c.state
FROM cells c
LEFT JOIN cells n ON abs(n.y - c.y) <= 1 AND abs(n.x - c.x) <= 1 AND (n.y <> c.y OR n.x <> c.x)
GROUP BY c.y, c.x, c.state
HAVING count(*) FILTER (WHERE n.state = c.state) > 0 OR count(*) FILTER (WHERE n.state <> c.state) < 2
ORDER BY state, lat, lng;
