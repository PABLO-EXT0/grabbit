# ORCHESTRATOR (one long-lived session)

You do NOT write feature code. You launch one sub-session per phase, gate it, merge it into the shared `main` tree, and move on.

## Setup (once)
1. Read CLAUDE.md and PLAN.md.
2. Create `handoff/ORCHESTRATOR_LOG.md` and keep it updated after every step (phase, status, commit, problems). If your context gets long, finish your current step, update the log, and write `handoff/orchestrator.md` (HANDOFF_TEMPLATE format) so a fresh orchestrator can resume.
3. If resuming: read `handoff/ORCHESTRATOR_LOG.md` and the latest phase handoff, continue at the first unfinished phase.

## Loop for each phase N
1. **Branch + worktree**
   ```
   git worktree add ../wt-phase-N -b phase-N main
   ```
2. **Start the sub-session with ONE prompt** (headless):
   ```
   cd ../wt-phase-N
   claude -p "Read CLAUDE.md, PLAN.md, phases/phase-N-*.md and the latest handoff in handoff/. Execute the phase completely. Finish by writing handoff/phase-N.md." \
     --permission-mode acceptEdits --max-turns 200
   ```
   (Check `claude --help` for the flags in the installed version.) One prompt, no follow-up chatting.
3. **Gate** (all must pass, else go to Retry):
   - `handoff/phase-N.md` exists, has every section from HANDOFF_TEMPLATE.md, Status: DONE
   - Acceptance commands from the phase file pass when YOU run them in the worktree
   - `ruff check` and `pytest` are green
4. **Retry** (max 2): start a NEW headless session with one prompt: "Read handoff/phase-N.md and phases/phase-N-*.md. These acceptance checks failed: <output>. Fix only that and update the handoff."
   If still failing: stop, log it, and report to the user.
5. **Merge into the shared tree**
   ```
   git checkout main && git merge --no-ff phase-N -m "merge: phase N"
   pytest   # full suite on main
   git tag phase-N-done
   git worktree remove ../wt-phase-N
   ```
   Resolve merge conflicts yourself (keep both sides' intent), re-run tests.
6. **Archive:** the sub-session is finished; its handoff in `handoff/` is its archive. Append to `handoff/ORCHESTRATOR_LOG.md`: phase, commit, what the next phase must know.

## Order
0 → 1 → (2 and 3 in parallel in separate worktrees, merge one after the other, 2 first) → 4 → 5 → 6.

## Finish
After phase 6 on `main`: run the project-level "Definition of done" checklist from PLAN.md, write `handoff/FINAL.md` (what exists, how to run, known limits), and report to the user.
