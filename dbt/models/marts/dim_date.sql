-- One row per day in the reporting window, with that day's weather.
with days as (
    select unnest(generate_series(
        timestamp '{{ var("start_date") }}',
        timestamp '{{ var("end_date_exclusive") }}' - interval 1 day,
        interval 1 day
    ))::date as date_day
)

select
    d.date_day,
    isodow(d.date_day)::int as weekday_number,
    dayname(d.date_day) as weekday_name,
    h.holiday_name,
    case
        when isodow(d.date_day) >= 6 or h.holiday_date is not null then 'Weekend or holiday'
        else 'Workday'
    end as day_type,
    w.high_f,
    w.low_f,
    w.rain_in,
    w.snow_in,
    w.wind_mph,
    case
        when w.snow_in >= 1 then 'Snow, 1+ inch'
        when w.rain_in > 0 then 'Rain or light snow'
        when w.rain_in = 0 then 'Dry'
    end as day_weather,
    case
        when w.high_f < 32 then 'Under 32°F'
        when w.high_f < 50 then '32-49°F'
        when w.high_f < 65 then '50-64°F'
        when w.high_f < 80 then '65-79°F'
        when w.high_f >= 80 then '80°F+'
    end as high_temperature
from days as d
left join {{ ref('stg_weather') }} as w on d.date_day = w.weather_date
left join {{ ref('federal_holidays') }} as h on d.date_day = h.holiday_date
