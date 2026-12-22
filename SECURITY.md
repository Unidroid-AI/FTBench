# Security policy

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's private vulnerability reporting
(**Security → Report a vulnerability**) on this repository. We aim to acknowledge within three working days.

## Scope

FTBench runs third-party policy code. In the default `isolated` mode the policy container has no network, a
read-only root filesystem, all capabilities dropped, `no-new-privileges`, and memory and process limits. The
simulator runs in a separate container from a digest-pinned image. Reports about escaping this isolation, tampering
with results, or leaking credentials (such as the BenchHub API key) into run folders or logs are in scope.

`trusted` mode deliberately gives the policy network access and is not a security boundary.
