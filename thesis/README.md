# Thesis (LaTeX)

IEEEtran document. Build from the repo root with `make thesis`, or here:

```sh
latexmk -pdf main.tex
```

`latexmk` ships with MacTeX / BasicTeX (macOS) and MiKTeX / TeX Live (Windows).

Everything the PDF build needs is in `prism-uploads/`. The appendix forms
(`acceptance.pdf`, `counsels.pdf`) are committed with their signatures
blacked out because the repo is public. For the printed copy, keep the signed
scans next to them as `acceptance.signed.pdf` / `counsels.signed.pdf`
(gitignored) and swap them in.

The text was last synced from the Prism project's revised manuscript
(`rec_manu_main.tex`) on 2026-12-01. Prism is retired; edit here. The panel's
revision log source is `docs/panel/2026-06-revision-response-log.tex`.
