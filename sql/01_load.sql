-- 把六个 CSV 读成表。邮编前缀补足 5 位，时间转成时间类型。
CREATE OR REPLACE TABLE raw_orders AS
SELECT order_id,
       customer_id,
       order_status                                           AS status,
       try_cast(order_purchase_timestamp AS TIMESTAMP)        AS bought_at,
       try_cast(order_approved_at AS TIMESTAMP)               AS paid_at,
       try_cast(order_delivered_carrier_date AS TIMESTAMP)    AS handed_at,
       try_cast(order_delivered_customer_date AS TIMESTAMP)   AS delivered_at,
       try_cast(order_estimated_delivery_date AS TIMESTAMP)   AS promised_at
FROM read_csv('{raw}/olist_orders_dataset.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE raw_items AS
SELECT order_id,
       product_id,
       seller_id,
       try_cast(price AS DOUBLE)          AS price,
       try_cast(freight_value AS DOUBLE)  AS freight
FROM read_csv('{raw}/olist_order_items_dataset.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE raw_customers AS
SELECT customer_id,
       lpad(customer_zip_code_prefix, 5, '0')  AS zip,
       customer_state                          AS state
FROM read_csv('{raw}/olist_customers_dataset.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE raw_sellers AS
SELECT seller_id,
       lpad(seller_zip_code_prefix, 5, '0')  AS zip,
       seller_state                          AS state
FROM read_csv('{raw}/olist_sellers_dataset.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE raw_products AS
SELECT product_id,
       try_cast(product_weight_g AS DOUBLE) / 1000.0          AS kg,
       try_cast(product_length_cm AS DOUBLE)
         * try_cast(product_height_cm AS DOUBLE)
         * try_cast(product_width_cm AS DOUBLE) / 1000.0      AS litres
FROM read_csv('{raw}/olist_products_dataset.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE raw_geolocation AS
SELECT lpad(geolocation_zip_code_prefix, 5, '0')      AS zip,
       try_cast(geolocation_lat AS DOUBLE)            AS lat,
       try_cast(geolocation_lng AS DOUBLE)            AS lng,
       strip_accents(lower(trim(geolocation_city)))   AS city,
       geolocation_state                              AS state
FROM read_csv('{raw}/olist_geolocation_dataset.csv', header = true, all_varchar = true);
