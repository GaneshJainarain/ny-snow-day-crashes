-- Two tables, both split into one folder per year:
--   crashes   date, county, surface, severity, crashes, year   (crashes = how many reports share that row)
--   snowfall  date, county, inches, year                       (one row per county per day)

-- 1. What is in the lake?  [SELECT, GROUP BY]
-- Always SUM(crashes): each row is already a count, so COUNT(*) would be wrong.
SELECT year, MIN(date) AS first_day, MAX(date) AS last_day, SUM(crashes) AS crashes
FROM crashes
GROUP BY year
ORDER BY year;

-- 2. Which counties had the most crashes on snow or ice in 2024?  [WHERE, HAVING]
-- Filtering on year means the engine opens one folder instead of four. Many lakes bill by data read.
SELECT county, SUM(crashes) AS icy_crashes
FROM crashes
WHERE year = 2024
  AND surface IN ('Snow/Ice', 'Slush')
GROUP BY county
HAVING SUM(crashes) >= 500
ORDER BY icy_crashes DESC;

-- 3. Can I trust the road surface column?  [CASE, data quality]
SELECT year,
       SUM(crashes) AS crashes,
       ROUND(100.0 * SUM(CASE WHEN surface = 'Unknown' THEN crashes ELSE 0 END) / SUM(crashes), 1) AS pct_unknown
FROM crashes
GROUP BY year
ORDER BY year;

-- 4. Which counties have crashes but no snowfall readings?  [LEFT JOIN to find gaps]
SELECT c.county, SUM(c.crashes) AS crashes
FROM crashes c
LEFT JOIN (SELECT DISTINCT county FROM snowfall) s ON s.county = c.county
WHERE s.county IS NULL
GROUP BY c.county
ORDER BY crashes DESC;

-- 5. How do crashes change with snowfall?  [CTEs, JOIN]
-- Total crashes per day BEFORE joining, or each snowfall row would be repeated.
-- Start from snowfall so days with zero crashes still count.
WITH daily AS (
    SELECT date, county, SUM(crashes) AS crashes
    FROM crashes
    GROUP BY date, county
),
county_days AS (
    SELECT s.county, s.inches, COALESCE(d.crashes, 0) AS crashes
    FROM snowfall s
    LEFT JOIN daily d ON d.date = s.date AND d.county = s.county
    WHERE EXTRACT(MONTH FROM s.date) IN (11, 12, 1, 2, 3, 4)
),
no_snow AS (
    SELECT county, AVG(crashes) AS usual
    FROM county_days
    WHERE inches < 0.1
    GROUP BY county
),
banded AS (
    SELECT crashes, usual,
           CASE WHEN inches < 0.1 THEN '1) none'
                WHEN inches <= 1 THEN '2) 0.1-1'
                WHEN inches <= 3 THEN '3) 1-3'
                WHEN inches <= 6 THEN '4) 3-6'
                WHEN inches <= 10 THEN '5) 6-10'
                ELSE '6) 10+' END AS snow_band
    FROM county_days
    JOIN no_snow ON no_snow.county = county_days.county
)
SELECT snow_band,
       COUNT(*) AS county_days,
       ROUND(100.0 * (SUM(crashes) / SUM(usual) - 1), 0) AS pct_change
FROM banded
GROUP BY snow_band
ORDER BY snow_band;

-- 6. What were the three worst icy days of each year?  [window function: RANK]
WITH daily AS (
    SELECT year, date, SUM(crashes) AS icy_crashes
    FROM crashes
    WHERE surface IN ('Snow/Ice', 'Slush')
    GROUP BY year, date
),
ranked AS (
    SELECT year, date, icy_crashes,
           RANK() OVER (PARTITION BY year ORDER BY icy_crashes DESC) AS place
    FROM daily
)
SELECT year, place, date, icy_crashes
FROM ranked
WHERE place <= 3
ORDER BY year, place;

-- 7. Which days were furthest above normal for that weekday?  [window function: moving average]
-- Within one weekday, the previous 4 rows are the previous 4 weeks.
WITH daily AS (
    SELECT date, SUM(crashes) AS crashes
    FROM crashes
    GROUP BY date
),
compared AS (
    SELECT date, crashes,
           AVG(crashes) OVER (PARTITION BY EXTRACT(DOW FROM date) ORDER BY date
                              ROWS BETWEEN 4 PRECEDING AND 1 PRECEDING) AS usual
    FROM daily
)
SELECT date, crashes, ROUND(usual, 0) AS usual, ROUND(crashes - usual, 0) AS extra
FROM compared
WHERE usual IS NOT NULL
ORDER BY extra DESC
LIMIT 10;
