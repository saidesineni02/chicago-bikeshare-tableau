{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='file_month') }}
-- One row per source row, with the first rule it breaks, if any. A changed file replaces its month.
select
    *,
    date_diff('second', started_at, ended_at) / 60.0 as duration_min,
    case
        when ended_at < started_at then 'ends before it starts'
        when date_diff('second', started_at, ended_at) < 60 then 'shorter than 1 minute'
        when date_diff('second', started_at, ended_at) >= 86400 then 'longer than 24 hours'
    end as broken_rule
from {{ ref('stg_trips') }}
{% if is_incremental() %}
where loaded_at > (select coalesce(max(loaded_at), timestamp '1900-01-01') from {{ this }})
{% endif %}
