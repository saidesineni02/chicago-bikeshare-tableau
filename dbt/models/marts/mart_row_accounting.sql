-- Every source row, counted once: either loaded or rejected for one stated reason.
select
    coalesce(rejected_because, 'loaded') as outcome,
    count(*) as source_rows,
    count(*) / sum(count(*)) over () as share
from {{ ref('int_trips_resolved') }}
group by 1
order by 2 desc
