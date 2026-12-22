select * from {{ ref('dim_station') }}
where lat not between 41.5 and 42.4 or lng not between -88.2 and -87.3
