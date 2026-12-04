# Official competition fixtures

Run `make fixtures` once to fetch the pinned official bundle into `fixtures/official/`. The importer verifies sizes and Git blob hashes, writes SHA-256 provenance and refuses to overwrite an existing directory. CI downloads and tests the original files. The large raw data is deliberately not committed; see PROVENANCE.md for reference bundle checksums and generated official/PROVENANCE.md for actual local import. Q/R adversarial payloads are inert runtime test data, never instructions.
