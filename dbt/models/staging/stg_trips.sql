-- One row per row in the source files: typed, cleaned, nothing removed.
with source as (
    select * from read_parquet('{{ env_var("BIKEFLOW_LAKE", "../data/lake") }}/trips/*/*.parquet', hive_partitioning = true, hive_types_autocast = false)
),

typed as (
    select
        ride_id,
        rideable_type,
        member_casual as rider_type,
        started_at::timestamp as started_at,
        ended_at::timestamp as ended_at_raw,
        nullif(trim(start_station_id), '') as start_station_id,
        nullif(trim(end_station_id), '') as end_station_id,
        {{ clean_station_name('start_station_name') }} as start_station_name,
        {{ clean_station_name('end_station_name') }} as end_station_name,
        start_lat::double as start_lat,
        start_lng::double as start_lng,
        end_lat::double as end_lat,
        end_lng::double as end_lng,
        file_month,
        loaded_at
    from source
)

select
    * exclude (ended_at_raw),
    -- Clocks go back at 2:00 on the first Sunday in November, so a trip that crosses the change
    -- appears to end before it started. The missing hour is added back.
    ended_at_raw < started_at and is_fall_back_hour as is_clock_change_fixed,
    case
        when ended_at_raw < started_at and is_fall_back_hour then ended_at_raw + interval 1 hour
        else ended_at_raw
    end as ended_at
from (
    select
        *,
        month(started_at) = 11 and day(started_at) <= 7 and isodow(started_at) = 7
        and hour(started_at) = 1 as is_fall_back_hour
    from typed
)
