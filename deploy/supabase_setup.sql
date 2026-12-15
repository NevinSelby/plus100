-- Plus100 analytics: run this in your Supabase project's SQL editor. Safe to re-run.
-- Creates the events table and the stats function the admin dashboard reads.

create table if not exists usage_events (
  id bigint generated always as identity primary key,
  ts timestamptz not null default now(),
  kind text not null,                  -- 'request' or 'prediction'
  path text,
  visitor text,                        -- one-way hash (ip + browser)
  ip text,                             -- raw client address, for the site owner
  home text, away text, context text, neutral boolean
);
alter table usage_events add column if not exists ip text;   -- tables made before the column existed
create index if not exists usage_events_ts on usage_events (ts);
create index if not exists usage_events_kind on usage_events (kind);

-- locked down: only the service key (used by the server) can touch it
alter table usage_events enable row level security;

-- A visitor counts once they have run the site or app (an /api/ call): link previews,
-- crawlers and scanners fetch a page but never call the API. Days and months are UTC.
create or replace function usage_stats() returns jsonb
language sql security definer set search_path = public as $$
  with v as (select visitor, ts, ip from usage_events where visitor is not null and path like '/api/%')
  select jsonb_build_object(
    'since', coalesce((select extract(epoch from min(ts)) from usage_events), extract(epoch from now())),
    'unique_visitors', (select count(distinct visitor) from v),
    'visitors_today', (select count(distinct visitor) from v where ts >= current_date),
    'visitors_30d', (select count(distinct visitor) from v where ts >= current_date - 29),
    'total_requests', (select count(*) from usage_events where kind = 'request'),
    'total_predictions', (select count(*) from usage_events where kind = 'prediction'),
    'by_sport', (select coalesce(jsonb_object_agg(s, n), '{}'::jsonb) from (
        select case when context in ('nba', 'nfl', 'cfb', 'tennis') then context else 'soccer' end as s, count(*) as n
        from usage_events where kind = 'prediction' group by 1) x),
    'daily', (select jsonb_agg(jsonb_build_object(
          'date', to_char(d, 'YYYY-MM-DD'),
          'visitors', (select count(distinct visitor) from v where ts >= d and ts < d + 1),
          'predictions', (select count(*) from usage_events where kind = 'prediction' and ts >= d and ts < d + 1),
          'requests', (select count(*) from usage_events where kind = 'request' and ts >= d and ts < d + 1)) order by d)
        from (select current_date - 29 + i as d from generate_series(0, 29) as i) dd),
    'monthly', (select coalesce(jsonb_agg(jsonb_build_object(
          'month', to_char(m, 'YYYY-MM'),
          'visitors', (select count(distinct visitor) from v where date_trunc('month', ts) = m),
          'predictions', (select count(*) from usage_events where kind = 'prediction' and date_trunc('month', ts) = m),
          'requests', (select count(*) from usage_events where kind = 'request' and date_trunc('month', ts) = m)) order by m desc), '[]'::jsonb)
        from (select distinct date_trunc('month', ts) as m from usage_events) mm),
    'top_matchups', (select coalesce(jsonb_agg(m.j order by m.n desc), '[]'::jsonb) from (
        select count(*) as n, jsonb_build_object('matchup', home || ' v ' || away, 'n', count(*)) as j
        from usage_events where kind = 'prediction' and home is not null
        group by home, away order by count(*) desc limit 10) m),
    'recent', (select coalesce(jsonb_agg(r.j), '[]'::jsonb) from (
        select jsonb_build_object('ts', extract(epoch from ts)::bigint, 'home', home, 'away', away,
          'context', context, 'neutral', neutral, 'visitor', visitor, 'ip', ip) as j
        from usage_events where kind = 'prediction' order by ts desc limit 50) r),
    'visitors', (select coalesce(jsonb_agg(x.j order by x.last desc), '[]'::jsonb) from (
        select max(ts) as last, jsonb_build_object('visitor', visitor,
          'ip', (array_remove(array_agg(ip order by ts desc), null))[1], 'n', count(*),
          'last', extract(epoch from max(ts))::bigint) as j
        from v group by visitor order by max(ts) desc limit 20) x)
  );
$$;
-- it returns visitor addresses: only the server's service key may call it
revoke execute on function usage_stats() from public, anon, authenticated;

-- the API caches the table layout: reload it so a column added above is seen at once
notify pgrst, 'reload schema';
