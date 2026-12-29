# Public data sources

## Brandimarte flexible job-shop instances

The project bundles the JSON forms of Brandimarte MK01-MK10 from the public SchedulingLab instance repository.

- Source repository: https://github.com/SchedulingLab/fjsp-instances
- Source directory: `brandimarte/`
- Metadata: `src/fjsp_opt/benchmark_data/brandimarte/instances.json`
- Local use: benchmark evaluation only. Main-scenario setup, maintenance and due-date results remain self-built scenario results.
- Reference handling: published optimum values are used where available. For instances without a single optimum, the published upper bound is reported as the reference.

The public benchmark runner uses fixed seeds and writes the reference type beside every result so an upper bound is not presented as an optimum.
