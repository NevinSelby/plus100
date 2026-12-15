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

-- The dashboard's data, compact so the page can filter it any way without asking again:
--   hours: one row per device per hour in which it used the site or app (an /api/ call;
--          link previews, crawlers and scanners fetch pages but never call the API)
--   preds: one row per device, matchup and day (a reload or Back re-asks the server;
--          that is the same prediction, counted once)
create or replace function usage_stats() returns jsonb
language sql security definer set search_path = public as $$
  select jsonb_build_object(
    'since', (select extract(epoch from min(ts))::bigint from usage_events),
    'hours', (select coalesce(jsonb_agg(jsonb_build_array(h, visitor, n, ip)), '[]'::jsonb) from (
        select extract(epoch from date_trunc('hour', ts))::bigint as h, visitor, count(*) as n,
               (array_remove(array_agg(ip order by ts desc), null))[1] as ip
        from usage_events where visitor is not null and path like '/api/%' group by 1, 2) x),
    'preds', (select coalesce(jsonb_agg(jsonb_build_array(t, visitor, s, home, away, ip) order by t desc), '[]'::jsonb) from (
        select extract(epoch from min(ts))::bigint as t, visitor, home, away, min(ip) as ip,
               case when context in ('nba', 'nfl', 'cfb', 'tennis') then context else 'soccer' end as s
        from usage_events where kind = 'prediction' and visitor is not null and home is not null
        group by visitor, home, away, s, ts::date) y)
  );
$$;
-- it returns visitor addresses: only the server's service key may call it
revoke execute on function usage_stats() from public, anon, authenticated;

-- the API caches the table layout: reload it so a column added above is seen at once
notify pgrst, 'reload schema';
