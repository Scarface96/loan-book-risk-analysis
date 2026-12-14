-- Month-end loan book: outstanding balance, portfolio at risk and write-offs.
-- PAR30 = balance more than 30 days past due / total outstanding balance.
SELECT
    snapshot_month,
    SUM(status = 'Active')                                                        AS active_loans,
    ROUND(SUM(CASE WHEN status = 'Active' THEN balance ELSE 0 END), 0)            AS outstanding,
    ROUND(SUM(CASE WHEN dpd_bucket IN ('31-60', '61-90', '90+') THEN balance ELSE 0 END)
          / SUM(CASE WHEN status = 'Active' THEN balance ELSE 0 END), 4)          AS par30,
    ROUND(SUM(CASE WHEN dpd_bucket = '90+' THEN balance ELSE 0 END)
          / SUM(CASE WHEN status = 'Active' THEN balance ELSE 0 END), 4)          AS par90,
    ROUND(SUM(CASE WHEN status = 'Written off' THEN balance ELSE 0 END), 0)       AS written_off
FROM loan_performance
GROUP BY snapshot_month
ORDER BY snapshot_month;
