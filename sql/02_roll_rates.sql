-- Roll rates: where loans in each arrears bucket are one month later.
WITH moves AS (
    SELECT
        loan_id,
        LAG(dpd_bucket) OVER (PARTITION BY loan_id ORDER BY snapshot_month) AS from_bucket,
        dpd_bucket                                                          AS to_bucket
    FROM loan_performance
)
SELECT
    from_bucket,
    to_bucket,
    COUNT(*)                                                                 AS loans,
    ROUND(1.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY from_bucket), 4) AS share
FROM moves
WHERE from_bucket IN ('Current', '1-30', '31-60', '61-90', '90+')
GROUP BY from_bucket, to_bucket
ORDER BY
    CASE from_bucket WHEN 'Current' THEN 0 WHEN '1-30' THEN 1 WHEN '31-60' THEN 2
                     WHEN '61-90' THEN 3 ELSE 4 END,
    to_bucket;
