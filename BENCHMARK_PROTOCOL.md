# Benchmark protocol

## Main scenario

The main scenario is self-built and is used for setup, maintenance, release-time, due-date, sensitivity and robustness experiments. Its metrics must be labeled as self-built simulation results.

## Exact micro instance

The four-job, three-operation instance is solved with CP-SAT and the repository's exact enumerator. It is an oracle for that small instance only. It does not establish global optimality for the main scenario.

## Brandimarte MK01-MK10

The bundled MK01 file is a public reference instance from the source listed in benchmarks/README.md. The loader uses zero setup, zero release time and a large due date so the comparison focuses on makespan and feasibility. Do not combine MK01 makespan with the main scenario's setup or due-date metrics.

## Reporting rules

- Keep the seed, iteration budget and restart budget in every benchmark report.
- Report the objective definition alongside the result.
- Keep solver status and schedule validation separate from the heuristic score.
- Do not describe benchmark makespan as a factory improvement.
