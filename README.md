# Zaqzouq Studio (زقزوق)

Production engine and control room for the kids' YouTube channel **زقزوق** (@zaqzouq2kids).

- `studio/`: the animation engine (vector character rigs, scenes, CC0 sound library, mixing and mastering, QC) and `worker.py`. The worker produces an episode and 2 Shorts from a spec in `studio/specs/`, with no AI involved.
- `web/`: the control room on Vercel. It has password login, private storage in Vercel Blob, live updates over Server-Sent Events, and buttons that queue real jobs.
- `.github/workflows/produce.yml`: the always-on worker on GitHub Actions. It handles the daily episode, on-demand runs and retries.
- `seed/`: earlier channel work, imported once into the control room.

AI (Claude) writes new episode specs and improves the code. Everything repetitive runs here as code.

No keys or account data are stored in this repository. The worker authenticates to the control room with GitHub's short-lived OIDC token. YouTube credentials live only in the repository's encrypted Actions secrets.
