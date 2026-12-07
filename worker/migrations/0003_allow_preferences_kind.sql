-- Allow 'preferences' in records.kind alongside existing values (worker/jobs.ts).
-- SQLite requires recreating the table to widen a CHECK constraint while preserving all rows.
create table records_new (
    kind text not null check (kind in ('cv', 'draft', 'version', 'review', 'label', 'preferences')),
    key text not null,
    value text not null,
    updated_at text not null,
    primary key (kind, key)
);

insert into records_new (kind, key, value, updated_at)
select kind, key, value, updated_at from records;

drop table records;
alter table records_new rename to records;
