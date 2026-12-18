# Project rules

These are the working rules for this project, as set by Pablo.

1. The coordinator (the session that talks to Pablo) plans, delegates and reviews. It does not do the work itself.
2. All work goes to new threads or subagents running Haiku 5.5 (`claude-haiku-5-5`) or a cheaper model. Use Sonnet only if Haiku fails the same task twice.
3. Never reuse a session. Each piece of work gets a fresh thread or subagent.
4. When a thread finishes and commits its work, mark it resolved.
5. If anything is unclear, ask Pablo. Do not guess.
6. UI changes start with cheap mockups. Pablo picks the look (one or more) before the real rework.
7. Release flow once changes are done: open a PR, merge to main, bump the version, publish to the updater feed.
