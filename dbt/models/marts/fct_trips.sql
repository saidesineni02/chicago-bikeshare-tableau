-- One row per valid trip.
select
    t.ride_id,
    t.started_at::date as trip_date,
    hour(t.started_at)::int as start_hour,
    t.started_at,
    t.ended_at,
    t.duration_min,
    t.rider_type,
    case t.rideable_type when 'electric_bike' then 'electric' when 'classic_bike' then 'classic' else t.rideable_type end as bike_type,
    s.station_key as start_station_key,
    e.station_key as end_station_key,
    t.is_clock_change_fixed
from {{ ref('int_trips_resolved') }} as t
left join {{ ref('int_station_ids') }} as s on t.start_station_id = s.station_id
left join {{ ref('int_station_ids') }} as e on t.end_station_id = e.station_id
where t.rejected_because is null
