# Editing this Wiki

The wiki's pages live in the main repository, in
[`.github/wiki/`](https://github.com/speedyrulz/Spellcast3d/tree/main/.github/wiki), so they're reviewed in pull
requests like code and stay in step with it.

**To change a page,** edit its `.md` file in `.github/wiki/` and open a pull request. When it merges into `main`, the
**Wiki** workflow (`.github/workflows/wiki.yml`) copies the folder into this wiki. You can also run that workflow by
hand from the *Actions* tab.

> Edits made directly on the wiki's web pages are **overwritten** at the next publish. Make changes in the
> repository instead.

## Conventions

- One file per page. The file name is the page title with spaces as hyphens: `Getting-Started.md` is
  *Getting Started*.
- Link to other pages by file name without `.md`: `[Configuration](Configuration)`, or with a heading:
  `[Ports](Configuration#ports)`.
- `_Sidebar.md` and `_Footer.md` appear on every page. Add new pages to `_Sidebar.md` and to the list on `Home.md`.
- Link to repository files with full URLs (`https://github.com/speedyrulz/Spellcast3d/blob/main/…`). Relative links
  resolve against the wiki, not the repository.
- `.github/` is left out of release zips, so wiki pages never ship to artists.
