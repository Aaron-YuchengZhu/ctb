# Fixtures

- `ctb_sample.xlsx` / `input_sample.xlsx`: desensitized real-format samples (CTB 12.3 / 要货计划回复 12.7).
- `parsed_snapshot.json`: parser output for the coding-phase algorithm tests (P1-2).
- `counter_example.json`: hand-built CtbModel/InputRecord snapshot for the guard-rail case
  `target == 0 but current != 0` plus locked-week / out-of-range invariants.
