-- yt-autopilot WEB schema — applied live to the dedicated "yt-autopilot" Supabase
-- project (ref titldhnlvkeuapfevqbi) via migration yt_autopilot_web_schema.
-- Re-run this file in SQL Editor on a fresh project to reproduce the website DB.
create extension if not exists pgcrypto;

create table if not exists public.yt_projects (
  id uuid primary key default gen_random_uuid(),
  topic text not null default '',
  title text not null default '',
  niche text not null default 'finance',
  mode text not null default 'long' check (mode in ('long','shorts')),
  voice text not null default 'en-IN-NeerjaNeural',
  script jsonb not null default '{"scenes":[]}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.yt_videos (
  id uuid primary key default gen_random_uuid(),
  project_id uuid references public.yt_projects(id) on delete set null,
  title text not null default '',
  niche text not null default '',
  mode text not null default 'long',
  voice text not null default '',
  status text not null default 'ready',
  storage_path text not null default '',
  size_bytes bigint not null default 0,
  duration_sec numeric not null default 0,
  created_at timestamptz not null default now()
);

alter table public.yt_projects enable row level security;
alter table public.yt_videos enable row level security;

grant select, insert, update, delete on public.yt_projects to anon, authenticated;
grant select, insert, update, delete on public.yt_videos to anon, authenticated;

drop policy if exists "yt_projects public demo access" on public.yt_projects;
create policy "yt_projects public demo access" on public.yt_projects for all to anon, authenticated using (true) with check (true);

drop policy if exists "yt_videos public demo access" on public.yt_videos;
create policy "yt_videos public demo access" on public.yt_videos for all to anon, authenticated using (true) with check (true);

insert into storage.buckets (id, name, public) values ('yt-renders', 'yt-renders', true)
on conflict (id) do nothing;

drop policy if exists "yt-renders anon insert" on storage.objects;
create policy "yt-renders anon insert" on storage.objects for insert to anon, authenticated with check (bucket_id = 'yt-renders');
drop policy if exists "yt-renders anon update" on storage.objects;
create policy "yt-renders anon update" on storage.objects for update to anon, authenticated using (bucket_id = 'yt-renders') with check (bucket_id = 'yt-renders');
drop policy if exists "yt-renders anon delete" on storage.objects;
create policy "yt-renders anon delete" on storage.objects for delete to anon, authenticated using (bucket_id = 'yt-renders');
drop policy if exists "yt-renders anon select" on storage.objects;
create policy "yt-renders anon select" on storage.objects for select to anon, authenticated using (bucket_id = 'yt-renders');
