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

create or replace function usage_stats() returns jsonb
language sql security definer set search_path = public as $$
  select jsonb_build_object(
    'since', coalesce((select extract(epoch from min(ts)) from usage_events),
                      extract(epoch from now())),
    'unique_visitors', (select count(distinct visitor) from usage_events),
    'total_requests', (select count(*) from usage_events where kind = 'request'),
    'total_predictions', (select count(*) from usage_events where kind = 'prediction'),
    'daily', (select coalesce(jsonb_agg(d.j order by d.day), '[]'::jsonb) from (
        select ts::date as day, jsonb_build_object(
          'date', to_char(ts::date, 'YYYY-MM-DD'),
          'requests', count(*) filter (where kind = 'request'),
          'predictions', count(*) filter (where kind = 'prediction'),
          'visitors', count(distinct visitor)) as j
        from usage_events where ts > now() - interval '30 days'
        group by ts::date) d),
    'monthly', (select coalesce(jsonb_agg(m.j order by m.month desc), '[]'::jsonb) from (
        select date_trunc('month', ts) as month, jsonb_build_object(
          'month', to_char(date_trunc('month', ts), 'YYYY-MM'),
          'requests', count(*) filter (where kind = 'request'),
          'predictions', count(*) filter (where kind = 'prediction'),
          'visitors', count(distinct visitor)) as j
        from usage_events group by 1) m),
    'top_matchups', (select coalesce(jsonb_agg(m.j order by m.n desc), '[]'::jsonb) from (
        select count(*) as n, jsonb_build_object(
          'matchup', home || ' v ' || away, 'n', count(*)) as j
        from usage_events where kind = 'prediction' and home is not null
        group by home, away order by count(*) desc limit 10) m),
    'recent', (select coalesce(jsonb_agg(r.j), '[]'::jsonb) from (
        select jsonb_build_object(
          'ts', extract(epoch from ts)::bigint, 'home', home, 'away', away,
          'context', context, 'neutral', neutral, 'visitor', visitor,
          'ip', ip) as j
        from usage_events where kind = 'prediction'
        order by ts desc limit 100) r),
    'visitors', (select coalesce(jsonb_agg(v.j order by v.last desc), '[]'::jsonb) from (
        select max(extract(epoch from ts))::bigint as last, jsonb_build_object(
          'visitor', visitor,
          'ip', (array_remove(array_agg(ip order by ts desc), null))[1],
          'n', count(*),
          'last', max(extract(epoch from ts))::bigint) as j
        from usage_events where visitor is not null
        group by visitor order by max(ts) desc limit 20) v)
  );
$$;
-- it returns visitor addresses: only the server's service key may call it
revoke execute on function usage_stats() from public, anon, authenticated;

-- the API caches the table layout: reload it so a column added above is seen at once
notify pgrst, 'reload schema';
