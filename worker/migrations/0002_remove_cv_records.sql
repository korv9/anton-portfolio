-- Remove retired CV, profile draft/version, and label records; only 'review' stays active (worker/jobs.ts).
delete from records where kind in ('cv', 'draft', 'version', 'label');
