-- One row per day. The source has one row per day and element, in tenths of metric units.
select
    strptime("DATE", '%Y%m%d')::date as weather_date,
    max(case when "ELEMENT" = 'TMAX' then "DATA_VALUE"::double / 10 * 9 / 5 + 32 end) as high_f,
    max(case when "ELEMENT" = 'TMIN' then "DATA_VALUE"::double / 10 * 9 / 5 + 32 end) as low_f,
    max(case when "ELEMENT" = 'PRCP' then "DATA_VALUE"::double / 254 end) as rain_in,
    max(case when "ELEMENT" = 'SNOW' then "DATA_VALUE"::double / 25.4 end) as snow_in,
    max(case when "ELEMENT" = 'AWND' then "DATA_VALUE"::double / 10 * 2.23694 end) as wind_mph
from read_parquet('{{ env_var("BIKEFLOW_LAKE", "../data/lake") }}/weather/weather.parquet')
-- Q_FLAG is set when NOAA's own checks reject a reading.
where coalesce("Q_FLAG", '') = ''
group by 1
