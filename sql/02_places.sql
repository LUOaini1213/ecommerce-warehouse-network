-- 坐标表。一个邮编前缀有很多个点，取经纬度的中位数，个别错点就不起作用。
-- 先去掉落在巴西经纬度范围以外的点。
CREATE OR REPLACE TABLE geo_points AS
SELECT * FROM raw_geolocation
WHERE lat BETWEEN -34.0 AND 5.5 AND lng BETWEEN -74.0 AND -34.5;

CREATE OR REPLACE TABLE zip_points AS
SELECT zip,
       median(lat)                 AS lat,
       median(lng)                 AS lng,
       mode(state ORDER BY state)  AS state
FROM geo_points
GROUP BY zip;

-- 27 个州首府，作为候选仓的位置。
CREATE OR REPLACE TABLE capitals AS
SELECT s.state,
       median(g.lat)  AS lat,
       median(g.lng)  AS lng,
       count(*)       AS points
FROM states s
JOIN geo_points g ON g.state = s.state AND g.city = s.capital
GROUP BY s.state
ORDER BY s.state;

-- 两点之间的球面直线距离（公里）。
CREATE OR REPLACE MACRO distance_km(lat1, lng1, lat2, lng2) AS
  2 * 6371.0 * asin(sqrt(least(1.0,
      pow(sin(radians(lat2 - lat1) / 2), 2)
      + cos(radians(lat1)) * cos(radians(lat2)) * pow(sin(radians(lng2 - lng1) / 2), 2))));
