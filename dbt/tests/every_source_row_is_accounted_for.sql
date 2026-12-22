-- Loaded plus rejected must equal the rows in the files.
select * from (
    select
        (select sum(source_rows) from {{ ref('mart_row_accounting') }}) as accounted,
        (select count(*) from {{ ref('stg_trips') }}) as in_files,
        (select source_rows from {{ ref('mart_row_accounting') }} where outcome = 'loaded') as loaded,
        (select count(*) from {{ ref('fct_trips') }}) as in_fact
)
where accounted <> in_files or loaded <> in_fact
