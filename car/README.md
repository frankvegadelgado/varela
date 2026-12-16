# CAR experiment campaign

Run the complete bounded medium-size campaign from the repository root:

```powershell
python car\run_all.py --profile medium
```

The experiments run sequentially to keep memory use predictable. Each graph
has a 120-second default limit, expensive exact solvers have smaller limits,
and every driver writes its JSON/CSV result into this directory. The campaign
also writes `run_all_results.json` with commands, exit states, and timings.

The medium profile caps every generated graph at 200 vertices. The dedicated
scaling suite uses 50, 100, and 200 vertices so that a scaling slope can be
estimated. Dense generators are additionally bounded by their edge budgets.

If execution is interrupted, resume completed, still-current experiments with:

```powershell
python car\run_all.py --profile medium --resume
```

Useful controls:

```powershell
python car\run_all.py --profile medium --dry-run
python car\run_all.py --list
python car\run_all.py --profile medium --only bipartite regular
python car\run_all.py --profile medium --timeout 60
```

`--resume` checks timestamps and does not accept output older than the current
runner, experiment driver, or Varela algorithm. Use `--force` to rerun selected
experiments even when combined with `--resume`.

When the campaign finishes, return to this chat with the `car/` folder in the
workspace. The primary files for analysis are `run_all_results.json` and each
`car_*.json`; CSV files are convenient for tables and plots.
