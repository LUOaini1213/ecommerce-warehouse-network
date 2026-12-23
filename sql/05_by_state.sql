-- 现状：每个州收到和发出的订单各占多少。
SELECT s.state,
       avg((o.to_state = s.state)::INT)    AS destination_share,
       avg((o.from_state = s.state)::INT)  AS origin_share
FROM states s
CROSS JOIN orders o
GROUP BY 1
ORDER BY 1;
