# T01 — specification tests

Source contract: reference dev commit d007dae97530b60ffc41e9258743848d2307d626. Mandatory route inventory and worked payload tests; corrected A–H fixture counts and invariants. Engine-dependent scenario assertions automatically activate when B01/B03/B04 arrive. HTTP contract tests that need B06/B10 are explicitly pending; three behavioral tests for replay/error/RBAC still need integration bodies when those APIs exist, and must not be counted as passed. T02 runs actual full A–R integration. No live API/persistence claims.
