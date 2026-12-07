# Contributing

Build on it, fork it, send it back. Pull requests are welcome.

Good first contributions:
- A loader for another source (Linear, Azure DevOps, a CSV from Jira).
- Better prompts, with a before-and-after on the sample data.
- More scrubber cases: a name or handle it misses is a bug worth a test.

Ground rules:
- **Never commit real tickets, names, emails or keys.** Use the synthetic sample or make your own. `out/` and code maps are ignored for a reason.
- Keep the agents about work, not people: no output may name, rank or blame a person. The guard in `wdmwg/agents.py` and its tests must keep passing.
- Add a test for what you change, and run `pytest -q` before you open the pull request.
