conda is in `../conda/`

`libconda` aims to provide the important conda model objects without importing global context.
Context-like behavior should be explicit and passed in via values/configuration.

1. Bootstrap from upstream conda
   - [x] Copy/adapt implementations for `VersionOrder`, `MatchSpec`, and `Channel` into `libconda/`.
   - [x] Copy/adapt focused tests for these classes into `tests/`.
   - [x] Copy/add only required dependencies for this first pass (`constants`, exceptions, helpers).

2. Remove metaclass caching behavior
   - [x] Remove metaclass tricks from copied models.
   - [x] Provide explicit class factory methods (`.cached(...)`) instead.
   - [x] Keep normal constructors non-caching.

3. Make context requirements explicit
   - [ ] Replace hard-coded channel defaults/subdirs with injectable config objects.
   - [ ] Define a stable public API for parser/channel configuration.

4. Parity and hardening
   - [ ] Expand tests toward upstream parity for tricky parsing + URL/channel behavior.
   - [ ] Add targeted fuzz/regression cases from upstream where practical.

5. Project hygiene
   - [ ] Record open design questions in `QUESTIONS.md`.
   - [ ] Split this work into small commits once behavior is reviewed.
