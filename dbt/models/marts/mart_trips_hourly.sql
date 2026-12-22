-- Tableau source 1. One row per date, hour, rider type and bike type that had trips.
select
    t.trip_date,
    t.start_hour,
    t.rider_type,
    t.bike_type,
    count(*)::int as trips,
    sum(t.duration_min) as ride_minutes,
    any_value(d.weekday_number) as weekday_number,
    any_value(d.day_type) as day_type,
    any_value(d.high_f) as high_f,
    any_value(d.rain_in) as rain_in,
    any_value(d.snow_in) as snow_in,
    any_value(d.wind_mph) as wind_mph,
    any_value(d.day_weather) as day_weather,
    any_value(d.high_temperature) as high_temperature
from {{ ref('fct_trips') }} as t
inner join {{ ref('dim_date') }} as d on t.trip_date = d.date_day
group by 1, 2, 3, 4
