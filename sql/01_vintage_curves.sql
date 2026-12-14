-- Vintage curves: share of each quarter's loans that have ever been more than
-- 30 days past due by each month on book. A vintage is shown only up to the
-- month on book that all of its loans have reached, so every point on a curve
-- covers the same loans.
WITH RECURSIVE mobs(mob) AS (
    SELECT 1 UNION ALL SELECT mob + 1 FROM mobs WHERE mob < 18
),
last_month AS (
    SELECT CAST(substr(MAX(snapshot_month), 1, 4) AS INT) * 12
         + CAST(substr(MAX(snapshot_month), 6, 2) AS INT) AS n
    FROM loan_performance
),
loan_vintage AS (
    SELECT
        loan_id,
        substr(origination_month, 1, 4) || '-Q'
            || ((CAST(substr(origination_month, 6, 2) AS INT) + 2) / 3)          AS vintage,
        (SELECT n FROM last_month)
            - (CAST(substr(origination_month, 1, 4) AS INT) * 12
               + CAST(substr(origination_month, 6, 2) AS INT))                    AS months_observed
    FROM loans
),
vintage_reach AS (
    -- the month on book that every loan in the vintage has reached
    SELECT vintage, MIN(months_observed) AS max_mob
    FROM loan_vintage
    GROUP BY vintage
),
first_30 AS (
    SELECT loan_id, MIN(months_on_book) AS mob_first_30
    FROM loan_performance
    WHERE dpd_bucket IN ('31-60', '61-90', '90+', 'Written off')
    GROUP BY loan_id
)
SELECT
    v.vintage,
    m.mob                                                                        AS months_on_book,
    COUNT(*)                                                                     AS loans,
    ROUND(AVG(CASE WHEN f.mob_first_30 <= m.mob THEN 1.0 ELSE 0.0 END), 4)       AS ever_30_plus
FROM loan_vintage v
CROSS JOIN mobs m
JOIN vintage_reach r ON r.vintage = v.vintage AND m.mob <= r.max_mob
LEFT JOIN first_30 f USING (loan_id)
GROUP BY v.vintage, m.mob
ORDER BY v.vintage, m.mob;
