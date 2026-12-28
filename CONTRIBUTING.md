# Contributing

Thank you for helping. Reports of wrong figures and unclear sentences are as useful as code.

## Report a problem

Open an issue with the form. In the app, **Help, Create a problem report** writes a file with versions and the last log lines. Read it before you attach it: issues are public. Never post keys, company figures or annual reports that are not public.

Report a weakness in security as [SECURITY.md](SECURITY.md) says, not as an issue.

## Change something

1. For anything larger than a small fix, open an issue first, so nobody works in vain.
2. Fork the repository and make a branch.
3. [docs/building.md](docs/building.md) shows how to build and test.
4. Open a pull request. The checks run by themselves.

The maintainer brings an accepted change into the working repository and publishes it from there. Your name stays on the commit. [docs/releasing.md](docs/releasing.md) explains the way.

## Rules of the code

- The list of modules, agents and methods in `backend/config/architecture.yaml` is the design. A change of a method needs a reason and a source.
- The synthetic run must give the same figures before and after: `uv run python scripts/synthetic_figures.py`. The stored figures come from an Intel Core processor; add `--near` if yours differs in the last digits. If a change is meant to alter figures, say so and show the difference.
- No invented data. Test data is synthetic and says so in its name.
- Never weaken a test to make it pass.
- A fetched page never enters a prompt, and every request passes the check for company data.
- Comments are short sentences, only where the code cannot say it.
- New packages need a permissive licence. Run `node scripts/notices.mjs` afterwards.

By sending a change you agree that it is published under the MIT licence.
