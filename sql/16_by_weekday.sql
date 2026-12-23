-- 一周里每天各有多少包裹交给承运商、多少付款得到确认（1 = 周一，7 = 周日）。
SELECT d.weekday,
       avg((isodow(o.handed_at) = d.weekday)::INT)                    AS handed_share,
       avg((isodow(least(o.paid_at, o.handed_at)) = d.weekday)::INT)  AS paid_share
FROM (SELECT unnest(range(1, 8)) AS weekday) d
CROSS JOIN orders_all o
WHERE o.drop_reason IS NULL
GROUP BY 1
ORDER BY 1;
