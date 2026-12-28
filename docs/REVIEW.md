# Review policy

Review each phase when it is built, and all of `dev` against `main` before a merge. The reviewer reports findings and changes nothing. Include new and untracked files.

## Passes

Make a separate pass for each:

1. **Bugs:** wrong results, failure paths, time zones, retries, duplicates and partial data.
2. **Security and privacy:** secrets, permissions, untrusted text treated as instructions, unapproved spending or publishing, and anything in the repo or its public logs that a stranger shouldn't read.
3. **Matches the documents:** the change does what its phase in `docs/plan.md` and the spec say, with nothing missing. Flag anything extra.
4. **Proof:** each success criterion has real evidence. Flag weakened checks, and local tests presented as proof of a live service.
5. **Standards:** `docs/STANDARDS.md` and `AGENTS.md`.

## Findings

A finding is **Important** if the change breaks behaviour that should work, exposes private data, can spend or publish without approval, or breaks a rule in `AGENTS.md`. Give its location, what goes wrong, how to reproduce it and the smallest fix. Important findings are fixed before the merge.

Report at most five nits. Say what wasn't checked. The owner decides when to merge.
