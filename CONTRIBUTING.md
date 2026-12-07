# Contributing

## Branches
- `main` is always deployable. Never commit to `main` directly; every change goes through a PR.
- Create branches from `main` and name them `<type>/<short-description>`, for example
  `feat/expense-import`, `fix/booking-overlap`, `docs/project-foundation`.
  Add the issue number if there is one: `feat/42-expense-import`.
- One topic per branch. Keep PRs small.

## Commit messages
We use [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <description>

<body: why the change was made>
```

- **type**: `feat`, `fix`, `refactor`, `perf`, `test`, `docs`, `build` (dependencies, Docker),
  `ci`, `chore`.
- **scope** (optional): a backend app (`core`, `finance`, `clients`, `staff`, `services`,
  `scheduling`, `payroll`, `vouchers`, `messaging`, `reports`), `frontend` or `infra`.
- **description**: imperative mood ("add", not "added"), lower case, no full stop,
  at most 72 characters.
- **body** (optional for small changes): explain *why*, not *what*; the diff already shows what.
  Wrap lines at 72 characters.
- Last line `Closes #42` or `Refs #42` when there is an issue.
- No AI attribution: no `Co-Authored-By`, "Generated with" or emoji footers.

Examples:

```
feat(finance): add monthly budget alerts
fix(scheduling): ignore cancelled items in station conflict check
docs: add ADR for the SMS provider
```

## Pull requests
1. Run lint and tests locally before you push (see "Checks" in `README.md`).
   CI runs the same checks on every PR; both jobs must pass before the merge.
2. Check the whole branch, not only the last commit: `git diff main...HEAD`.
3. Title: the same format as a commit subject, for example `feat(finance): add expense import`.
4. Description: fill in the template (`.github/pull_request_template.md`). Short is fine.
5. The project owner reviews every PR (`.github/CODEOWNERS` requests the review automatically).
6. Merge with **squash and merge**, so the PR title becomes the commit on `main`.
   Delete the branch after the merge.
