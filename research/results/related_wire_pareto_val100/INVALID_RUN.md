# Invalid experimental run

The official loader selected the imported `CurrentOptimizer` class before the
declared `MyOptimizer`. The fixed-shape wire compaction was never invoked.
Do not use this run as evidence for the proposed wire polish. Preserved for audit.
The corrected entry imports its parent module instead of a class and is covered
by the official-loader contract test. Replacement: related_wire_pareto_v2_val100.
