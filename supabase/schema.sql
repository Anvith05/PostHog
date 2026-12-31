-- yt-autopilot — optional Supabase mirror of render runs.
-- Apply in SQL Editor of YOUR OWN (dedicated) Supabase project. See docs/DEPLOYMENT.md.
-- Local SQLite stays the source of truth; this table is a queryable mirror for dashboards.

create table if not exists public.yt_runs (
    id            bigint generated always as identity primary key,
    slug          text not null unique,
    topic         text not null default '',
    niche         text not null default 'explainer',
    title         text not null default '',
    provider      text not null default '',          -- ollama|gemini|groq|openrouter|user-file|template-offline
    score         integer not null default 0,        -- compliance heuristic 0-100 (not a monetization score)
    publishable   boolean not null default false,
    files         jsonb not null default '{}'::jsonb, -- {video, thumbnail, srt} names in yt-renders bucket
    created_at    timestamptz not null default now(),
    updated_at    timestamptz not null default now()
);

-- Row Level Security: only the service-role key (server-side) can read/write.
-- The anon/publishable key gets nothing — run metadata is not public data.
alter table public.yt_runs enable row level security;

drop policy if exists "yt_runs service role only" on public.yt_runs;
create policy "yt_runs service role only" on public.yt_runs
    for all
    using (auth.role() = 'service_role')
    with check (auth.role() = 'service_role');

-- Private storage bucket for rendered files (final.mp4 / thumbnails / srt).
-- Uploads go through the service role from the renderer; nothing public by default.
insert into storage.buckets (id, name, public)
values ('yt-renders', 'yt-renders', false)
on conflict (id) do nothing;
