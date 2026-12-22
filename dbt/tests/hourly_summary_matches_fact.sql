-- The table Tableau reads must add up to the fact table.
select * from (
    select
        (select sum(trips) from {{ ref('mart_trips_hourly') }}) as in_summary,
        (select count(*) from {{ ref('fct_trips') }}) as in_fact
)
where in_summary <> in_fact
