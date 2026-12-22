select * from {{ ref('fct_trips') }} where duration_min < 1 or duration_min >= 1440
