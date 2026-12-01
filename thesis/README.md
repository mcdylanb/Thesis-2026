# Thesis (LaTeX)

IEEEtran document. Build from the repo root with `make thesis`, or here:

```sh
latexmk -pdf main.tex
```

`latexmk` ships with MacTeX / BasicTeX (macOS) and MiKTeX / TeX Live (Windows).

The figures in `prism-uploads/` are in git. The appendix also embeds
`prism-uploads/acceptance.pdf` and `prism-uploads/counsels.pdf` (signed forms
and adviser records). They are gitignored because the repo is public, so copy
them in by hand before building.

The text was last synced from the Prism project's revised manuscript
(`rec_manu_main.tex`) on 2026-12-01. Prism is retired; edit here. The panel's
revision log source is `docs/panel/2026-06-revision-response-log.tex`.
