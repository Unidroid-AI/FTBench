`ftbench policy`: `init` scaffolds a policy from four templates (blank, torch, openpi-remote, gr00t-remote);
`hash` pins the files in `weights/`; `check` runs the folder and image checks, `brain-comm check`, the policy's
load and two task-shaped probe calls (action shape, NaN and Inf, latency, determinism) in about a minute without
the simulator; `presets` and `pull` fetch ready policies pinned by image digest, commit and weight sha256, with
resumable downloads. `ftbench run --policy-preset` runs one. `images/brain-python` builds a slim and a PyTorch
image for custom policies. See docs/policies.md.
