# Contributing to Agentic C-Suite

Thanks for thinking about contributing! Every kind of help is welcome, from a typo fix to a whole new company.

## Easy ways to start

- **Add a company model.** Copy `examples/software_company.yaml`, give it a `title:`, and change the
  departments and instructions for a new industry. It shows up in the app's company switcher automatically.
- **Add a model provider.** Add an entry to `examples/providers.yaml` with its three tiers.
- **Improve the docs.** If something confused you, it will confuse others too.
- **Report a bug or share feedback** with the [issue forms](https://github.com/chithudas/agentic-c-suite/issues/new/choose).

## Making a change

1. Fork the repo and create a branch.
2. Install it in a virtual environment, as in the [Quick start](README.md#quick-start) (Python 3.10+).
3. Make your change. Keep it small and focused.
4. Run the offline tests: `python3 test_agentic_os.py` (no API keys or network needed).
5. Open a pull request saying what changed and why, with the line *"I have read CLA.md and agree to its
   terms."* ([CLA.md](CLA.md): you keep your copyright; the project may use your work under the AGPL and under
   the commercial licences that fund it).

## Questions

Open an issue. Be kind and patient with each other; everyone here is volunteering their time.
