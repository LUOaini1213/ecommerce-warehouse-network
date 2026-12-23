-- 2018 年按"交给承运商的那一周"看运输天数，用来看 5 月下旬的运输中断有多明显。
SELECT CAST(date_trunc('week', handed_at) AS DATE)  AS week,
       count(*)                                     AS parcels,
       median(transit_days)                         AS median_transit_days
FROM orders
WHERE handed_at >= '2018-04-02' AND handed_at < '2018-07-02'
GROUP BY 1
ORDER BY 1;
