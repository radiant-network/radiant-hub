-- Portal database (Postgres). Deletes the annotation and QC tasks of one batch of cases so that the Nextflow case
-- DAGs run them again. Replace <case_ids> (comma-separated) everywhere.
-- radiant-import must stay paused from step 2 until the batch's new radiant_germline_cnv_annotation tasks are registered.

-- ---------------------------------------------------------------------------------------------------
-- 1. Read-only checks.
-- ---------------------------------------------------------------------------------------------------

-- 1a. The batch's tasks, per type.
SELECT t.task_type_code, COUNT(DISTINCT t.id) AS tasks, COUNT(DISTINCT tc.case_id) AS cases
FROM public.task t
JOIN public.task_context tc ON tc.task_id = t.id
WHERE tc.case_id IN (<case_ids>)
  AND t.task_type_code IN ('radiant_germline_annotation', 'radiant_germline_cnv_annotation',
                           'radiant_somatic_annotation', 'quality_control_metrics')
GROUP BY t.task_type_code;

-- 1b. Tasks that also name a case outside the batch: must return 0 rows.
SELECT t.task_type_code, COUNT(DISTINCT t.id) AS tasks
FROM public.task t
JOIN public.task_context tc ON tc.task_id = t.id
WHERE t.id IN (SELECT task_id FROM public.task_context WHERE case_id IN (<case_ids>))
  AND t.task_type_code IN ('radiant_germline_annotation', 'radiant_germline_cnv_annotation',
                           'radiant_somatic_annotation', 'quality_control_metrics')
  AND (tc.case_id IS NULL OR tc.case_id NOT IN (<case_ids>))
GROUP BY t.task_type_code;

-- 1c. Notes and flags on their occurrences: the delete fails if one of these counts is not 0.
SELECT 'note' AS kind, COUNT(*) AS n FROM public.occurrence_note WHERE case_id IN (<case_ids>)
  AND task_id IN (SELECT id FROM public.task WHERE task_type_code IN ('radiant_germline_annotation',
                  'radiant_germline_cnv_annotation', 'radiant_somatic_annotation', 'quality_control_metrics'))
UNION ALL
SELECT 'flag', COUNT(*) FROM public.occurrence_flag WHERE case_id IN (<case_ids>)
  AND task_id IN (SELECT id FROM public.task WHERE task_type_code IN ('radiant_germline_annotation',
                  'radiant_germline_cnv_annotation', 'radiant_somatic_annotation', 'quality_control_metrics'));


-- ---------------------------------------------------------------------------------------------------
-- 2. The delete, in one transaction. Check the counts it prints against 1a before the COMMIT.
-- ---------------------------------------------------------------------------------------------------

BEGIN;

CREATE TEMP TABLE doomed_task ON COMMIT DROP AS
SELECT DISTINCT t.id
FROM public.task t
JOIN public.task_context tc ON tc.task_id = t.id
WHERE tc.case_id IN (<case_ids>)
  AND t.task_type_code IN ('radiant_germline_annotation', 'radiant_germline_cnv_annotation',
                           'radiant_somatic_annotation', 'quality_control_metrics');

-- Output documents referenced by these tasks only. Inputs (the gVCFs, the somatic VCFs) belong to the calling tasks.
CREATE TEMP TABLE doomed_document ON COMMIT DROP AS
SELECT DISTINCT thd.document_id AS id
FROM public.task_has_document thd
JOIN doomed_task d ON d.id = thd.task_id
WHERE thd.type = 'output'
  AND NOT EXISTS (SELECT 1 FROM public.task_has_document o
                  WHERE o.document_id = thd.document_id
                    AND o.task_id NOT IN (SELECT id FROM doomed_task));

SELECT (SELECT COUNT(*) FROM doomed_task) AS tasks, (SELECT COUNT(*) FROM doomed_document) AS documents;

DELETE FROM public.task_has_document WHERE task_id IN (SELECT id FROM doomed_task);
DELETE FROM public.task_context WHERE task_id IN (SELECT id FROM doomed_task);
DELETE FROM public.task WHERE id IN (SELECT id FROM doomed_task);
DELETE FROM public.document WHERE id IN (SELECT id FROM doomed_document);

-- COMMIT;   -- or ROLLBACK;


-- ---------------------------------------------------------------------------------------------------
-- 3. Read-only, after the COMMIT: 0.
-- ---------------------------------------------------------------------------------------------------

SELECT COUNT(*) FROM public.task t
JOIN public.task_context tc ON tc.task_id = t.id
WHERE tc.case_id IN (<case_ids>)
  AND t.task_type_code IN ('radiant_germline_annotation', 'radiant_germline_cnv_annotation',
                           'radiant_somatic_annotation', 'quality_control_metrics');
