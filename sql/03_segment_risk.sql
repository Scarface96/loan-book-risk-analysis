-- Risk by channel and credit score band. Early delinquency is measured on loans
-- with at least 6 months of history, so every loan has the same chance to fall behind.
WITH last_month AS (
    SELECT CAST(substr(MAX(snapshot_month), 1, 4) AS INT) * 12
         + CAST(substr(MAX(snapshot_month), 6, 2) AS INT) AS n
    FROM loan_performance
),
loan_flags AS (
    SELECT
        l.loan_id,
        l.channel,
        l.score_band,
        l.principal,
        (SELECT n FROM last_month)
            - (CAST(substr(l.origination_month, 1, 4) AS INT) * 12
               + CAST(substr(l.origination_month, 6, 2) AS INT))       AS months_observed,
        MAX(CASE WHEN p.months_on_book <= 6
                  AND p.dpd_bucket IN ('31-60', '61-90', '90+', 'Written off')
                 THEN 1 ELSE 0 END)                                    AS ever_30_by_6,
        MAX(p.status = 'Written off')                                  AS written_off,
        SUM(CASE WHEN p.status = 'Written off' THEN p.balance ELSE 0 END) AS written_off_amount
    FROM loans l
    LEFT JOIN loan_performance p USING (loan_id)
    GROUP BY l.loan_id
)
SELECT
    channel,
    score_band,
    COUNT(*)                                                           AS loans,
    ROUND(SUM(principal), 0)                                           AS disbursed,
    ROUND(AVG(CASE WHEN months_observed >= 6 THEN ever_30_by_6 END), 4) AS ever_30_by_month_6,
    ROUND(AVG(written_off), 4)                                         AS written_off_share,
    ROUND(SUM(written_off_amount) / SUM(principal), 4)                 AS loss_rate_to_date
FROM loan_flags
GROUP BY channel, score_band
ORDER BY channel, score_band;
