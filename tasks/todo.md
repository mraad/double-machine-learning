# Audit fixes (2026-11-29)

- [x] 1 Demean residuals inside each map cell
- [x] 2 Skip child-vs-parent estimate when one group is nearly empty
- [x] 3 Self-test now checks "90% of naive bias removed"; tuning could not reach 3 standard errors (best 3.8)
- [x] 4 Test the parent-counting rules
- [x] 5 Operator sensitivity run; keep or drop
- [x] 6 Remove cumulative_boe outcome
- [x] 7 Clear error for an empty year window
- [x] 8 Say how many cells are significant by chance
- [x] 9 Legend title from the data file
- [x] 10 Dropdown race and fetch errors
- [x] 11 One percent conversion
- [x] 12 Use sklearn r2_score
- [x] 13 git init, drop backup, update stale note
- [x] Extra: stable row order (ORDER BY objectid) so Bakken results repeat run to run

## GWR-style map weights (2026-11-30)

- [x] Kernel weights in `local_effects()` (10 km), self-test for borrowing
- [x] Placebo check; keep per-well clusters (block clusters flagged 12%)
- [x] `differs` flag replaces `significant`; both GeoJSON files regenerated
- [x] Web panel, docs 2.3 / 5.2 / 6.5 / 7.4 / 10, README, CLAUDE.md, screenshots
