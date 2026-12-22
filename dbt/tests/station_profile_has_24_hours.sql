select station_key, day_type
from {{ ref('mart_station_profile') }}
group by 1, 2
having count(*) <> 24 or count(distinct hour_of_day) <> 24
