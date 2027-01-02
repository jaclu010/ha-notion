# HACS default list: submission

This is the checklist for adding `jaclu010/ha-notion` to the HACS default list (the list that also feeds the Home Assistant Marketplace), and the pull request text to submit once 1.0.0 is released. **The pull request has not been opened.** The repository owner submits it.

Sources: the HACS publishing documentation (`hacs/documentation`: *publish/start*, *publish/include*, *publish/integration*, *publish/action*) and the `hacs/default` pull request template.

## Checklist

| Requirement | Status |
|---|---|
| Public GitHub repository, not a fork, not archived | ✅ |
| Repository description | ✅ "Notion databases and pages in Home Assistant" |
| Topics | ✅ `hacs`, `hacs-integration`, `home-assistant`, `notion` |
| Issues enabled | ✅ |
| README | ✅ with screenshots, features, install and setup |
| OSI license | ✅ MIT |
| `hacs.json` with `name` | ✅ `{"name": "Notion Workspace", "homeassistant": "2026.9.0"}` |
| One integration in `custom_components/<domain>/` | ✅ `custom_components/notion_workspace/` |
| `manifest.json` with `domain`, `documentation`, `issue_tracker`, `codeowners`, `name`, `version` | ✅ (version 1.0.0) |
| Brand icons | ✅ own design in `custom_components/notion_workspace/brand/` (no Notion or Home Assistant logos) |
| HACS action in the repository, no checks ignored | ✅ `.github/workflows/validate.yaml`, job `hacs` |
| Hassfest action in the repository | ✅ same workflow, job `hassfest` |
| Actions pass | ✅ on branch `v1.0.0` (hassfest, HACS "All (10) checks passed", tests). ⚠️ The HACS action reads repository data from the default branch, so run it again on `main` after the merge. |
| A full GitHub release (not a pre-release) created after the actions pass | ⏳ create `v1.0.0` after merging: `release.yaml` creates the release when the tag is pushed |
| The submitter is the owner or a major contributor | ✅ the owner submits |
| PR from a personal account fork, with "Allow edits by maintainers" on | ⏳ at submission |

## Steps for the owner

1. Merge `v1.0.0` into `main`.
2. Check that the *Validate* workflow passes on `main` (hassfest, HACS, tests). Start it by hand (*Actions → Validate → Run workflow*) if needed.
3. Tag `v1.0.0` and push the tag. The *Release* workflow creates the GitHub release.
4. Fork `hacs/default`, create a branch (for example `add-ha-notion`), and add the line below to the `integration` file in alphabetical order.
5. Open the pull request against `hacs/default`'s default branch with the text below. Tick *Allow edits by maintainers*.
6. The HACS bot runs its checks on the pull request. Fix anything it reports in this repository, then make a new release.

## The change

In the file `integration`, add this line in alphabetical order. The list is sorted case-insensitively by `owner/repo`, so it goes between the nearest entries that start with `jac…` and `jad…`:

```diff
+  "jaclu010/ha-notion",
```

## Pull request text

Title: `Adds new integration [jaclu010/ha-notion]`

```markdown
## Checklist

- [x] I've read the [publishing documentation](https://hacs.xyz/docs/publish/start).
- [x] I've added the [HACS action](https://hacs.xyz/docs/publish/action) to my repository.
- [x] (For integrations only) I've added the [hassfest action](https://developers.home-assistant.io/blog/2020/04/16/hassfest/) to my repository.
- [x] The actions are passing without any disabled checks in my repository.
- [x] I've added a link to the action run on my repository below in the links section.
- [x] I've created a new release of the repository after the validation actions were run successfully.

## Links

Link to current release: https://github.com/jaclu010/ha-notion/releases/tag/v1.0.0
Link to successful HACS action (without the `ignore` key): https://github.com/jaclu010/ha-notion/actions/runs/<run id on main>
Link to successful hassfest action (if integration): https://github.com/jaclu010/ha-notion/actions/runs/<run id on main>
```

Replace `<run id on main>` with the run of the *Validate* workflow on `main` after the merge. Its `hacs` and `hassfest` jobs run in the same workflow run.

## Notes

- `hacs.xyz` could not be reached when this was written, so the requirements were taken from the documentation's source on GitHub. Check the live page for changes before submitting.
- `hacs.json` has no `render_readme` key. It is no longer used: HACS always shows the README.
