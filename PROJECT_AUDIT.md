# Project audit and evidence boundary

## What this project demonstrates

This repository is a flexible job-shop scheduling prototype. It models machine alternatives, release times, due dates, sequence-dependent setup, maintenance windows and machine calendars, then compares dispatching rules, simulated annealing, local search and CP-SAT checks.

## Evidence classification

| Result | Classification | How to describe it |
| --- | --- | --- |
| Main scenario metrics | Self-built simulation result | Depends on the generated jobs, routes, processing times and weights |
| CP-SAT micro instance | Exact reference result | Exact only for the small instance and its stated assumptions |
| Brandimarte MK01-MK10 | Public benchmark result | Evaluated with the bundled provenance and objective definition |
| Robustness and sensitivity tables | Scenario experiment | They do not prove production deployment performance |

The main scenario is synthetic. The bundled public benchmark is used for an external reference point, while the setup, maintenance and due-date experiments remain specific to the self-built scenario.

## Reproducible workflow

    python -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    python run_project.py
    python -m pytest -q

outputs/run_metadata.json records the seed, objective weights, iteration budget, benchmark settings and scenario configuration.

## Before using plant data

Connect validated orders, BOM and routes, standard times, machine calendars, maintenance, changeover matrices, operator constraints, material availability and planning rules. Calibrate the decoder and objective weights against historical schedules before claiming production improvement.
