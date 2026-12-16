# Archived Official NBA Injury PDFs

This directory stores timestamped raw PDF snapshots fetched by `.github/workflows/nba-refresh.yml` from:

`https://ak-static.cms.nba.com/referee/injury/Injury-Report_YYYY-MM-DD_HH_MM(AM|PM).pdf`

Verified seed reports referenced in this repository (fetched 2026-12-16T06:44Z–06:46Z):
- `Injury-Report_2026-12-15_06_00PM.pdf` -> parsed into `../report_2026-12-15_1800ET.json`
- `Injury-Report_2026-12-15_10_30PM.pdf` -> parsed into `../report_2026-12-15_2230ET.json`
- Consecutive diff -> `../diff_latest.json`

Note: Binary PDF files are fetched and committed automatically by the scheduled GitHub Actions workflow (`nba-refresh.yml`) because the build sandbox restricts direct outbound downloads from `ak-static.cms.nba.com`.
