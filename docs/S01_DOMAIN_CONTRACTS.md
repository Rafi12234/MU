# S01 — domain contracts

Implemented pure domain dataclasses, enums, errors, ten protocol ports, event type and TypeScript DTOs using reference dev commit d007dae97530b60ffc41e9258743848d2307d626. Domain is stdlib-only; no DB access or application adapters are implemented here. SQL mapping, nullable unknown verification and exact approval/digest persistence follow B02/B10; no schema changes. Run architecture/domain tests, strict mypy, Ruff and web build. State transition behavior follows B04.
