---
name: pr
description: Verify and ship a Lexical change. Use for "open a PR", "ship this", "raise a PR", or "/pr".
---

# Verify, then ship

1. Require a committed feature branch, never the default branch.
2. Start one stack with `scripts/dev-local.sh up`.
3. Give a fresh read-only verifier the acceptance criteria. It must drive the running app, save screenshot/video evidence, and return only `FEATURE: works|broken`, expected, observed, and evidence paths. Fix and repeat with a fresh verifier if broken.
4. Run `scripts/verify.sh`, then `python e2e/run.py`. Never weaken a failing assertion merely to make the gate green.
5. Open the PR only after feature verification and regression checks pass. Lead the description with the observed feature result, evidence link, checks, and reproduction commands.

Do not use live Razorpay keys for verification. For payment work, require Razorpay test mode and verify both the browser result and backend entitlement state.
