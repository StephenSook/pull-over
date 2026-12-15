## What changes and why

<!-- One logical change. Say why, not only what. -->

## Checks run locally, each on its own exit code

- [ ] `python3 tools/check_repo.py`
- [ ] `python3 tools/check_banned_api.py`
- [ ] `python3 tools/numbers.py --check`
- [ ] Host tests: `ctest` and `python3 -m pytest -q tests/host`
- [ ] If `web/` changed: `npm run lint`, `npm run test` and `npm run build`

## If this touches a result or a claim

- [ ] Every number comes from a committed log.
- [ ] Replayed, recorded or simulated inputs are labelled.
- [ ] No surface claims something the code does not do.
