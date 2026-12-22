-- One row per station id seen in the trips, mapped to the id that represents the place.
-- A replaced station keeps its name but gets a new id. Ids that share a name and sit within
-- 250 m of each other are treated as one place, represented by the id used most recently.
with visits as (
    select start_station_id as station_id, start_station_name as station_name,
        start_lat as lat, start_lng as lng, started_at as seen_at
    from {{ ref('int_trips_resolved') }}
    where rejected_because is null and start_station_id is not null
    union all
    select end_station_id, end_station_name, end_lat, end_lng, ended_at
    from {{ ref('int_trips_resolved') }}
    where rejected_because is null and end_station_id is not null
),

ids as (
    select
        station_id,
        arg_max(station_name, seen_at) as station_name,
        median(lat) as lat,
        median(lng) as lng,
        min(seen_at) as first_seen_at,
        max(seen_at) as last_seen_at
    from visits
    group by 1
),

newest as (
    select * from ids
    qualify row_number() over (partition by station_name order by last_seen_at desc, station_id) = 1
)

select
    ids.*,
    case
        when 111320 * sqrt(
            power(ids.lat - newest.lat, 2)
            + power((ids.lng - newest.lng) * cos(radians(newest.lat)), 2)
        ) <= 250 then newest.station_id
        else ids.station_id
    end as station_key
from ids
inner join newest using (station_name)
