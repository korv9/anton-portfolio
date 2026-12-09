-- Multi-user account tables for jobBricks Google OAuth 2.0 (PKCE) & session storage.
-- Additive migration: preserves the legacy `records` table for backwards-compatible
-- JOB_ASSIST_TOKEN access and idempotent owner migration on first Google login.

create table if not exists users (
    id text primary key,
    email text not null unique,
    name text,
    avatar_url text,
    created_at text not null,
    last_login_at text not null
);

create table if not exists sessions (
    session_hash text primary key,
    user_id text not null references users(id) on delete cascade,
    expires_at text not null,
    created_at text not null
);

create index if not exists idx_sessions_user_id on sessions (user_id);
create index if not exists idx_sessions_expires_at on sessions (expires_at);

create table if not exists user_job_reviews (
    user_id text not null references users(id) on delete cascade,
    job_id text not null,
    status text not null check (
        status in (
            'new',
            'review',
            'interesting',
            'pass',
            'applied',
            'interview',
            'offer',
            'rejected',
            'closed'
        )
    ),
    note text not null default '' check (length(note) <= 4000),
    updated_at text not null,
    primary key (user_id, job_id)
);

create table if not exists user_preferences (
    user_id text primary key references users(id) on delete cascade,
    preferences_json text not null,
    updated_at text not null
);

create table if not exists user_cvs (
    user_id text primary key references users(id) on delete cascade,
    filename text,
    profile_json text not null,
    extracted_text text,
    updated_at text not null
);
