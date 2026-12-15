# Runbook

## Run

```bash
usdata run -c configs/breastmnist.yaml      # exit 0 succeeded, 1 gate failed, 2 input/config error
usdata health -c configs/breastmnist.yaml   # latest run, rule results, latest version
```

## When a run fails the gate (exit 1)

1. Open `<output>/reports/<run_id>.md` and read the rule table and the first 20 examples.
2. `usdata trace -c <config> <source_key>` shows why one record was rejected.
3. Decide with the data owner: fix the source and rerun, or, if the data is valid, record the reason
   and change `checks.max_reject_pct`. The config hash changes, so the decision is on record in `runs`.
4. Never edit the SQLite file by hand.

## Reproduce a dataset

Same input files, same config, same seed give the same version id. Compare `source_files.sha256`
and `config_hash` in `runs` to see what changed when two versions differ.

## Using the dataset

`<output>/versions/<version>/manifest.csv` lists `image_id, split, label, cluster_id, width, height, path`.
Paths are relative to the output directory. Cite the version id with any model trained on it.

## Identifiers

Set `USDATA_SALT` to a secret before using real patient data; the development default is public.
Keep the salt out of the repository. Changing it changes every pseudonym.
