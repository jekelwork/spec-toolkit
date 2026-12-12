# Contract: route `paths` in `project-context.toml`

Extends 003's [project-context contract](../../003-blast-radius-report/contracts/project-context.md).
Every file valid today stays valid.

## Shape

```toml
[blast_radius.routes]
# As before: a route mapped to a profile, matching no file for the PR report.
docs = "default"
# New: an inline table with the profile and the files of the route.
code = { profile = "implementation", paths = ["scripts/**"] }
github-write = { profile = "critical-review", paths = [".github/workflows/**"] }
```

## Validation (`project_context.validate_blast_radius`)

- A route value is a non-empty profile name, or a table with a required `profile` (non-empty
  string) and an optional `paths` (list of strings). Any other key is an error naming it.
- Each `paths` pattern is checked like `irreversible_failures[].paths` (`path_globs`; no `.` or
  empty segment, no trailing `/`, no backslash, no leading or trailing whitespace).
- `check_route_profiles` checks the `profile` of both forms against `agents.toml`.
- The plain validation warns, without failing, when a route pattern matches no tracked file,
  as it does for failure patterns.

## Meaning for the PR report

- A changed path takes the level of the profile of the route whose `paths` match it:
  `default` → low, `critical-review` → high, any other profile → normal.
- Several matching routes: the one giving the higher level wins; on a tie, the first in file
  order.
- No matching route: normal, profile `implementation`.
- 003's commands (`issue-block`, `plan-section`, `recheck`) read only the profile; `paths` do not
  change how an agent chooses a route.
