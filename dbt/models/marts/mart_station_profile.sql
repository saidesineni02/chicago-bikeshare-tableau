-- Tableau source 2. One row per station, day type and hour: an average day at that station.
-- The day starts at 4:00, when the system is quietest. net_bikes is arrivals minus departures.
with moves as (
    select start_station_key as station_key, started_at as moved_at, 1 as departures, 0 as arrivals
    from {{ ref('fct_trips') }} where start_station_key is not null
    union all
    select end_station_key, ended_at, 0, 1
    from {{ ref('fct_trips') }} where end_station_key is not null
),

counted as (
    select
        m.station_key, d.day_type, hour(m.moved_at)::int as hour_of_day,
        sum(m.departures) as departures, sum(m.arrivals) as arrivals
    from moves as m
    inner join {{ ref('dim_date') }} as d on m.moved_at::date = d.date_day
    group by 1, 2, 3
),

-- Days a station was in service, so that one opened in June is not averaged over a full year.
service as (
    select s.station_key, d.day_type, count(*) as days_in_service
    from {{ ref('dim_station') }} as s
    inner join {{ ref('dim_date') }} as d on d.date_day between s.first_seen_on and s.last_seen_on
    group by 1, 2
),

grid as (
    select
        v.station_key, v.day_type, v.days_in_service, h.hour_of_day::int as hour_of_day,
        ((h.hour_of_day + 20) % 24)::int as hour_order,
        coalesce(c.departures, 0) / v.days_in_service as avg_departures,
        coalesce(c.arrivals, 0) / v.days_in_service as avg_arrivals
    from service as v
    cross join (select unnest(range(24)) as hour_of_day) as h
    left join counted as c
        on v.station_key = c.station_key and v.day_type = c.day_type
        and h.hour_of_day = c.hour_of_day
),

running as (
    select
        *,
        avg_arrivals - avg_departures as net_bikes,
        sum(avg_arrivals - avg_departures) over (
            partition by station_key, day_type order by hour_order
        ) as running_net_bikes
    from grid
),

summary as (
    select
        station_key,
        day_type,
        any_value(days_in_service) as days_in_service,
        sum(avg_departures + avg_arrivals) as daily_moves,
        sum(net_bikes) filter (where hour_of_day between 6 and 9) as morning_net_bikes,
        sum(net_bikes) filter (where hour_of_day between 15 and 18) as evening_net_bikes,
        -- The day starts at zero, so zero is part of the range.
        greatest(max(running_net_bikes), 0) - least(min(running_net_bikes), 0) as daily_swing
    from running
    group by 1, 2
),

ranked as (
    select
        * exclude (days_in_service),
        rank() over (partition by day_type order by morning_net_bikes desc)::int as fill_rank,
        rank() over (partition by day_type order by morning_net_bikes)::int as empty_rank
    from summary
    -- Rarely used racks would only add noise to the map.
    where days_in_service >= 30 and daily_moves >= 2
)

select
    r.station_key,
    s.station_name,
    s.lat,
    s.lng,
    r.day_type,
    r.days_in_service::int as days_in_service,
    r.hour_of_day,
    r.hour_order,
    r.avg_departures,
    r.avg_arrivals,
    r.net_bikes,
    r.running_net_bikes,
    m.daily_moves,
    m.morning_net_bikes,
    m.evening_net_bikes,
    m.daily_swing,
    case
        when m.morning_net_bikes >= 3 then 'Fills up'
        when m.morning_net_bikes <= -3 then 'Empties'
        else 'Balanced'
    end as morning_pattern,
    m.fill_rank,
    m.empty_rank,
    -- 4AM, 5AM ... 3AM, for a readable axis.
    ((r.hour_of_day + 11) % 12 + 1) || case when r.hour_of_day < 12 then 'AM' else 'PM' end as hour_label
from running as r
inner join ranked as m using (station_key, day_type)
inner join {{ ref('dim_station') }} as s using (station_key)
