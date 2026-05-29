# Runner Coach Strava Importer

This package imports a Strava export ZIP file and creates normalized JSON/CSV files for later analysis.

## Usage

```bash
python strava_import.py /path/to/strava_export.zip
```

## Output

The importer writes files into `output/`:

- `runner_summary.json`
- `weekly_running_summary.csv`
- `weekly_all_activities_summary.csv`
- `strava_diagnostics.json`

## Structure

```text
runner_coach/
  strava/
    activity_merger.py
    cli.py
    constants.py
    csv_mapper.py
    exceptions.py
    importer.py
    models.py
    progress.py
    tcx_parser.py
    utils.py
    weekly_summary.py
    writers.py
strava_import.py
```
