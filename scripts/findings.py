"""Compute every number the README quotes about the data and write results/findings.json.

FCC_DUCKDB_PATH=~/data/fcc/fcc.duckdb uv run python scripts/findings.py
"""

import json
from pathlib import Path

import duckdb

from fcc_elt.settings import Settings

RESULTS = Path(__file__).parent.parent / "results" / "findings.json"

QUESTIONS = {
    "How many complaints did the FCC change a day or more after publishing them?": """
        -- Rows of the 2021 initial import are left out: they all carry the same dates.
        select
            count(*) as complaints,
            count_if(source_updated_at >= published_at + interval '1 day') as changed_later,
            round(100.0 * changed_later / complaints, 1)::double as pct
        from staging.stg_fcc__complaints
        where published_at > '2021-08-13'
    """,
    "How long after publishing do changes come?": """
        select quantile_cont(days, [0.25, 0.5, 0.75, 0.95])::decimal(6, 1)[] as quartiles_and_p95
        from (
            select date_diff('hour', published_at, source_updated_at) / 24 as days
            from staging.stg_fcc__complaints
            where published_at > '2021-08-13'
        )
    """,
    "Phone billing complaints, third quarter": """
        select year(filed_on) as year, count(*) as complaints
        from marts.fct_complaints
        where issue = 'Billing' and service = 'Phone' and month(filed_on) in (7, 8, 9)
        group by 1 order by 1
    """,
    "Unwanted calls that show the consumer's own state, by year": """
        select
            year(filed_month) as year,
            sum(complaints)::bigint as complaints,
            round(100.0 * sum(with_both_states) / sum(complaints), 1)::double as pct_known,
            round(100.0 * sum(from_own_state) / sum(with_both_states), 1)::double as pct_own_state
        from marts.agg_unwanted_calls_month
        group by 1 order by 1
    """,
    "Complaints filed in the months of the 2025 shutdown": """
        select filed_month::varchar as month, sum(complaints)::bigint as complaints
        from marts.agg_issue_mix_month
        where filed_month between '2025-08-01' and '2025-12-01'
        group by 1 order by 1
    """,
    "Highest rates of the last 12 complete months, and the busiest ZIP's share": """
        with last_year as (
            select state, filed_on, zip
            from marts.fct_complaints
            where
                filed_on >= (select date_trunc('month', max(filed_on)) from marts.fct_complaints)
                - interval '12 months'
                and filed_on < (select date_trunc('month', max(filed_on)) from marts.fct_complaints)
        ),
        zips as (
            select state, zip, count(*) as complaints from last_year group by all
        ),
        rates as (
            select state, avg(complaints_per_100k) as rate
            from marts.agg_state_month
            where
                is_complete_month
                and filed_month >= (select max(filed_month) from marts.agg_state_month)
                - interval '12 months'
            group by 1
        )
        select
            state,
            round(any_value(rate), 1)::double as per_100k_and_month,
            sum(complaints)::bigint as complaints,
            round(100.0 * max(complaints) / sum(complaints), 1)::double as busiest_zip_pct,
            (select round(median(rate), 1)::double from rates) as median_state
        from zips inner join rates using (state)
        where rate is not null
        group by 1 order by 2 desc limit 5
    """,
    "Most unusual state weeks": """
        select
            state, week_start::varchar as week_start, complaints,
            expected_complaints::double as expected, score::double as score
        from marts.agg_state_week_anomalies
        where is_anomaly
        order by score desc limit 5
    """,
    "What the most unusual weeks were about": """
        with weeks as (
            select state, week_start from marts.agg_state_week_anomalies
            order by score desc limit 5
        ),
        topics as (
            select weeks.state, weeks.week_start, service, issue, count(*) as complaints
            from weeks
            inner join marts.fct_complaints as complaint
                on
                    complaint.state = weeks.state
                    and date_trunc('week', complaint.filed_on) = weeks.week_start
            group by all
        )
        select state, week_start::varchar as week_start, service, issue, complaints
        from topics
        qualify row_number() over (partition by state, week_start order by complaints desc) <= 3
        order by state, week_start, complaints desc
    """,
    "How many state weeks are flagged?": """
        select count(*) as state_weeks, count_if(is_anomaly)::bigint as flagged
        from marts.agg_state_week_anomalies
    """,
}


def main() -> None:
    answers = {}
    with duckdb.connect(str(Settings.from_env().duckdb_path), read_only=True) as warehouse:
        for question, sql in QUESTIONS.items():
            cursor = warehouse.execute(sql)
            names = [column[0] for column in cursor.description]
            answers[question] = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
    RESULTS.write_text(json.dumps(answers, indent=2, default=str) + "\n")
    print(RESULTS.read_text())


if __name__ == "__main__":
    main()
