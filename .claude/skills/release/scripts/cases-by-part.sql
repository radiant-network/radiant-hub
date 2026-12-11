-- StarRocks, database radiant. Read-only: the cases to re-run, grouped by import part.

-- 1. Per part: its cases with an annotation task, and their number.
SELECT part, experimental_strategy,
       COUNT(DISTINCT case_id) AS cases,
       GROUP_CONCAT(DISTINCT CAST(case_id AS VARCHAR) ORDER BY case_id) AS case_ids
FROM staging_sequencing_experiment
WHERE task_type IN ('radiant_germline_annotation', 'radiant_germline_cnv_annotation', 'radiant_somatic_annotation')
GROUP BY part, experimental_strategy
ORDER BY part;

-- 2. The cases whose rows span several parts: 0 rows means each part is a clean batch.
SELECT case_id, GROUP_CONCAT(DISTINCT CAST(part AS VARCHAR) ORDER BY part) AS parts
FROM staging_sequencing_experiment
GROUP BY case_id
HAVING COUNT(DISTINCT part) > 1;

-- 3. The cases with a QC task but no annotation task in staging: they belong to no part, add them to any batch.
SELECT COUNT(DISTINCT tc.case_id) AS qc_only_cases
FROM radiant_jdbc.public.task t
JOIN radiant_jdbc.public.task_context tc ON tc.task_id = t.id
WHERE t.task_type_code = 'quality_control_metrics'
  AND tc.case_id NOT IN (SELECT DISTINCT case_id FROM staging_sequencing_experiment
                         WHERE task_type IN ('radiant_germline_annotation', 'radiant_germline_cnv_annotation',
                                             'radiant_somatic_annotation'));
