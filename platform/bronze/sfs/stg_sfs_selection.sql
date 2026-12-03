-- The laws kept from platform/configs/workers_ai/sfs_selection.yaml, repealed ones left out.
select * from {{ source('sfs', 'selection') }}
