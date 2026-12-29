# Public benchmark provenance

This folder includes the Brandimarte MK01 flexible job-shop instance in JSON form.

- Source repository: https://github.com/SchedulingLab/fjsp-instances
- Source file: `brandimarte/mk01.json`
- Public reference optimum for makespan: 40
- Retrieved and bundled for reproducible local evaluation

The benchmark loader maps the public machine indices to the project's `M01` style IDs and uses zero setup, zero release time, and a large due date. The public benchmark is evaluated on makespan and machine feasibility. The self-built scenario remains the place for setup, maintenance, release and due-date experiments.
