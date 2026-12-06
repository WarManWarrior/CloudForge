# Sprint 11A fixed repository corpus

These fixtures are **static analysis and template-rendering inputs**. They are not
production applications and are not started by the default corpus harness.

Fixture 12 is a malicious-escape fixture. It is inert in Sprint 11A: the harness
must never execute its Dockerfile, build it, or invoke Docker for it. Sprint 11B
owns the sandbox escape test.

The manifest is the single source of truth for expected tier, outcome, manager,
port, health path, and backing services.
