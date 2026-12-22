{{ config(materialized='view') }}
-- Adds the two rules that need the whole table or the reporting window.
select
    * exclude (broken_rule),
    case
        when copy_number > 1 then 'repeated in another file'
        when broken_rule is not null then broken_rule
        when started_at < date '{{ var("start_date") }}'
            or started_at >= date '{{ var("end_date_exclusive") }}' then 'starts outside the window'
    end as rejected_because
from (
    select
        *,
        row_number() over (partition by ride_id order by file_month) as copy_number
    from {{ ref('int_trips_checked') }}
)
