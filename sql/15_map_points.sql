-- 地图底图：把邮编坐标归到 0.4 度见方的小格，每格只留中心点和所在的州。
-- 只用公开的邮编坐标，不含任何订单或客户信息。
SELECT round(floor(lat / 0.4) * 0.4 + 0.2, 1)  AS lat,
       round(floor(lng / 0.4) * 0.4 + 0.2, 1)  AS lng,
       mode(state ORDER BY state)              AS state
FROM zip_points
GROUP BY floor(lat / 0.4), floor(lng / 0.4)
ORDER BY state, lat, lng;
