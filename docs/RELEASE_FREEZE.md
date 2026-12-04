# H05 human release approval and freeze record

**Status: NOT APPROVED — NOT FROZEN — DEMO NOT REHEARSED.**

H05 is a human milestone. A builder must not impersonate the reviewer, sign off
an unchecked requirement, invent a demo result, publish a release or prevent
further work without the owner's explicit decision.

## Before approval

- [ ] Identify exact candidate main SHA and verify its tree matches the tested PR head.
- [ ] Check full CI and all selected extension regression workflows at that SHA.
- [ ] Check clean-image reproduction; record actual results and skips.
- [ ] Complete local [demo rehearsal](DEMO_RUNBOOK.md) with synthetic records.
- [ ] Review [release scope and gaps](RELEASE_CANDIDATE.md), [acceptance](ACCEPTANCE.md)
  and [security assessment](SECURITY_SELF_ASSESSMENT.md).
- [ ] Confirm optional flags off or explicitly reviewed; Telegram defaults off; secrets remain private;
  demo auth isolated to loopback; no production targets.
- [ ] Confirm actual organizer freeze/deadline and approve selected scope or
  decline release until gaps are addressed.

| Field | Value |
| --- | --- |
| Release commit (full SHA) | Pending |
| CI run URLs and results | Pending |
| Clean-machine result | Pending |
| Demo rehearsal date and outcome | Pending |
| Selected scope / explicitly accepted residual gaps | Pending |
| Human approver and decision | Pending |
| Freeze timestamp with timezone | Pending |
| Final demo evidence | Pending |

Once explicitly approved, record the exact tested commit without changing its
tree, and preserve its evidence. Do not commit after freeze unless the human
reopens it and approves a new candidate after regression. This template does
not constitute approval or a freeze.
