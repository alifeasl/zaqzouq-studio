-- Zaqzouq control room: one-time setup for a free Supabase project. Paste into SQL Editor and press Run.
-- Creates: the key/value table that holds the control-room database document, a private media bucket,
-- and a read-only usage function for the daily watchdog. Nothing here is public.

create table if not exists public.zq_kv (
  key text primary key,
  value jsonb not null,
  rev bigint not null default 0,
  updated_at timestamptz not null default now()
);
-- only the server (service role) may touch it: RLS on, no policies for anon/authenticated users
alter table public.zq_kv enable row level security;
revoke all on public.zq_kv from anon, authenticated;

-- private bucket for videos, images and audio (50 MB per file on the free plan)
insert into storage.buckets (id, name, public, file_size_limit)
values ('zaqzouq', 'zaqzouq', false, 52428800)
on conflict (id) do update set public = false;

-- storage usage for the daily usage log (count and bytes of our bucket)
create or replace function public.zq_storage_usage()
returns json language sql security definer set search_path = '' as $$
  select json_build_object('files', count(*), 'bytes', coalesce(sum((metadata->>'size')::bigint), 0))
  from storage.objects where bucket_id = 'zaqzouq';
$$;
revoke all on function public.zq_storage_usage() from public, anon, authenticated;
grant execute on function public.zq_storage_usage() to service_role;
