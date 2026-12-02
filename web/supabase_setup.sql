-- Zaqzouq AI Studio — Supabase setup (idempotent: safe to run more than once). SQL Editor → New query → paste → Run.
-- Everything is private: RLS is ON for every table with NO policies for anon/authenticated users, so only the
-- server (service role key, kept in Vercel env) can read or write. The browser never talks to Supabase directly.

-- ===== 1. control-room document store (live state, daily logs, backups) =====
create table if not exists public.zq_kv (
  key text primary key,
  value jsonb not null,
  rev bigint not null default 0,
  updated_at timestamptz not null default now()
);

-- ===== 2. central studio database =====
create table if not exists public.zq_projects (
  id text primary key,                      -- episode slug, e.g. say-thank-you
  title_ar text, title_en text,
  kind text not null default 'episode',     -- episode | compilation | short
  status text not null default 'planned',   -- planned | producing | ready | failed | scheduled | published
  stages jsonb not null default '{}'::jsonb, -- stage -> done/failed (checkpoints)
  creative jsonb, qc jsonb,
  spec_path text,
  youtube_id text unique,
  scheduled_at timestamptz, published_at timestamptz,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);

create table if not exists public.zq_assets (
  id uuid primary key default gen_random_uuid(),
  project_id text references public.zq_projects(id) on delete set null,
  kind text not null,          -- video | image | audio | file
  role text,                   -- raw | final | short | thumbnail | character | scene | background | stem | before_mix | after_mix | sfx | music | subtitle | meta | qc | sheet
  path text not null unique,   -- storage path in bucket 'zaqzouq' (or archive location)
  sha256 text, bytes bigint, mime text,
  duration_s real, width int, height int,
  license text, source text, author text,
  label text,
  archived_to text,            -- e.g. google-drive file id, once archived
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create index if not exists zq_assets_project on public.zq_assets(project_id);
create index if not exists zq_assets_sha on public.zq_assets(sha256);

create table if not exists public.zq_tasks (            -- the durable command queue behind every control-room button
  id uuid primary key default gen_random_uuid(),
  action text not null,
  project_id text, scene text, note text,
  status text not null default 'pending',  -- pending | accepted | done | rejected
  result text, attempts int not null default 0,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create index if not exists zq_tasks_status on public.zq_tasks(status, created_at);

create table if not exists public.zq_runs (
  run_id text primary key,
  trigger text, status text, project_id text,
  started_at timestamptz, finished_at timestamptz,
  stage_seconds jsonb, github_run_id text, note text
);

create table if not exists public.zq_events (            -- operation log (every real step)
  id bigserial primary key,
  at timestamptz not null default now(),
  run_id text, agent text, kind text, stage text,
  msg text, tool text, detail text
);
create index if not exists zq_events_at on public.zq_events(at desc);
create index if not exists zq_events_kind on public.zq_events(kind, at desc);

create table if not exists public.zq_errors (
  id bigserial primary key,
  at timestamptz not null default now(),
  run_id text, project_id text, stage text,
  error text not null, fix text, resolved boolean not null default false
);

create table if not exists public.zq_decisions (
  id bigserial primary key,
  at timestamptz not null default now(),
  who text not null, decision text not null, reason text
);

create table if not exists public.zq_ideas (
  id uuid primary key default gen_random_uuid(),
  title text not null, theme text, lesson text,
  status text not null default 'new',   -- new | chosen | spec_written | produced | rejected
  source text, notes text,
  created_at timestamptz not null default now()
);

create table if not exists public.zq_competitors (
  id text primary key,                   -- YouTube channel id
  name text, url text, notes text, stats jsonb,
  checked_at timestamptz
);

create table if not exists public.zq_characters (
  id text primary key,                   -- zaqzouq | lulu | timo | mom
  name_ar text, name_en text, role text, bible jsonb
);

create table if not exists public.zq_agents (
  id text primary key,
  name_ar text, name_en text, specialty text, tools text[], skills text[]
);

create table if not exists public.zq_tools (
  name text primary key,
  area text, status text, license text, source text, test_result text,
  updated_at timestamptz not null default now()
);

create table if not exists public.zq_publish_queue (
  project_id text primary key references public.zq_projects(id) on delete cascade,
  scheduled_at timestamptz, status text not null default 'waiting',  -- waiting | uploading | private | scheduled | public | failed | held
  youtube_id text, attempts int not null default 0, last_error text,
  updated_at timestamptz not null default now()
);

create table if not exists public.zq_youtube_stats (
  id bigserial primary key,
  at timestamptz not null default now(),
  video_id text, scope text not null default 'video',   -- video | channel | traffic
  views bigint, likes bigint, comments bigint,
  watch_minutes real, avg_view_pct real, ctr real, data jsonb
);
create index if not exists zq_ytstats_video on public.zq_youtube_stats(video_id, at desc);

create table if not exists public.zq_usage (
  day date primary key,
  data jsonb not null,
  updated_at timestamptz not null default now()
);

-- ===== 3. lock every table to the server =====
do $$
declare t text;
begin
  foreach t in array array['zq_kv','zq_projects','zq_assets','zq_tasks','zq_runs','zq_events','zq_errors','zq_decisions',
                           'zq_ideas','zq_competitors','zq_characters','zq_agents','zq_tools','zq_publish_queue',
                           'zq_youtube_stats','zq_usage'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on public.%I from anon, authenticated', t);
  end loop;
end $$;

-- ===== 4. private file storage (50 MB per file on the free plan) =====
insert into storage.buckets (id, name, public, file_size_limit)
values ('zaqzouq', 'zaqzouq', false, 52428800)
on conflict (id) do update set public = false;

-- ===== 5. usage readings for the resource monitor (server only) =====
create or replace function public.zq_storage_usage()
returns json language sql security definer set search_path = '' as $$
  select json_build_object(
    'files', (select count(*) from storage.objects where bucket_id = 'zaqzouq'),
    'bytes', (select coalesce(sum((metadata->>'size')::bigint), 0) from storage.objects where bucket_id = 'zaqzouq'),
    'db_bytes', pg_database_size(current_database()));
$$;
revoke all on function public.zq_storage_usage() from public, anon, authenticated;
grant execute on function public.zq_storage_usage() to service_role;

-- keep the operation log small (the free database is 500 MB): drop events older than 90 days
create or replace function public.zq_prune()
returns json language sql security definer set search_path = '' as $$
  with d as (delete from public.zq_events where at < now() - interval '90 days' returning 1)
  select json_build_object('events_deleted', (select count(*) from d));
$$;
revoke all on function public.zq_prune() from public, anon, authenticated;
grant execute on function public.zq_prune() to service_role;

select 'zaqzouq setup ok' as result;
