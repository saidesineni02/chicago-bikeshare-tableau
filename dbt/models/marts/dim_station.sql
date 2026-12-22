-- One row per place, described by its most recently used id.
select
    station_key,
    arg_max(station_name, last_seen_at) as station_name,
    arg_max(lat, last_seen_at) as lat,
    arg_max(lng, last_seen_at) as lng,
    min(first_seen_at)::date as first_seen_on,
    max(last_seen_at)::date as last_seen_on,
    count(*) as station_ids
from {{ ref('int_station_ids') }}
group by 1
