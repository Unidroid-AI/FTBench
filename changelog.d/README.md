# Changelog fragments

Every pull request that changes behaviour adds one file here: `<issue>.<type>.md` for a change tied to an issue,
or `+<slug>.<type>.md` for one that is not. `<type>` is `added`, `changed`, `fixed` or `removed`.
Write one or two sentences for users. `towncrier build --version X.Y.Z` collects them into `CHANGELOG.md` at release time; do not edit `CHANGELOG.md` by hand.
