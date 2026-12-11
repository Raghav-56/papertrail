# AGENTS.md

PaperTrail is retired. The InfoGain reader in `Raghav-56/reading-stack` (`reader/`) now publishes papers. `papertrail.raghav56.tech` is a Caddy redirect to `infogain.raghav56.tech`, and no cron or timer runs these scripts. The primary checkout of this repo is `~/raghav/reading-stack/papertrail`, a separate clone that sits, gitignored, inside the reading-stack checkout. Change this repo only when a task names PaperTrail.

## Test

```bash
python3 -m unittest discover -s tests -v
```

The tests use only the standard library. They mock every network call and write only to temporary directories. CI runs them on Python 3.11 and 3.13.

## Run locally

Both scripts default to production paths. `papertrail.py` writes a digest into the Obsidian vault `~/raghav/Raghav-obsidian/Notes/Digests`, writes `daily.json` and `pool.json` into `/var/www/papertrail` and updates `pool_state.json` beside the script. `render_site.py` reads the vault and those JSON files and writes the HTML site and `papertrail.json` into `/var/www/papertrail`. Always pass temporary paths, and give `render_site.py` the same directory that `papertrail.py` wrote to:

```bash
T=$(mktemp -d) || exit 1
INFOGAIN_DIR="$T/infogain" python3 papertrail.py --vault-dir "$T/vault" --web-dir "$T/site" --pool-state "$T/pool_state.json"
python3 render_site.py --out-dir "$T/site" --vault-dir "$T/vault"
```

`papertrail.py` calls the live arXiv and Hacker News APIs. It reads suppressions and interest keywords from the sibling `../infogain` checkout unless `INFOGAIN_DIR` points elsewhere. The empty scratch path above makes it fall back to its built-in keywords.

## Do not

- Do not run either script without those flags.
- Do not add a cron job or timer, and do not point Caddy back at `/var/www/papertrail`. The reader replaced this feed.
- `item_id` is `sha1(url)[:12]`, a contract shared with InfoGain (`infogain/contracts.py`). Do not change it.
