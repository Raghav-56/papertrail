# AGENTS.md

PaperTrail is retired. The InfoGain reader in `Raghav-56/reading-stack` (`reader/`) now publishes papers. `papertrail.raghav56.tech` is a Caddy redirect to `infogain.raghav56.tech`, and no cron or timer runs these scripts. The primary checkout of this repo is `~/raghav/reading-stack/papertrail`, a separate clone that sits, gitignored, inside the reading-stack checkout. Change this repo only when a task names PaperTrail.

## Test

```bash
python3 -m unittest discover -s tests -v
```

The tests use only the standard library. They mock every network call and write only to temporary directories. CI runs them on Python 3.11 and 3.13.

## Run locally

Both scripts default to production paths: `/var/www/papertrail`, the Obsidian vault `~/raghav/Raghav-obsidian/Notes/Digests` and `pool_state.json` beside the script. Always pass temporary paths, and give `render_site.py` the same directory that `papertrail.py` wrote to, because it reads `pool.json` from there:

```bash
T=$(mktemp -d)
python3 papertrail.py --vault-dir "$T/vault" --web-dir "$T/site" --pool-state "$T/pool_state.json"
python3 render_site.py --out-dir "$T/site" --vault-dir "$T/vault"
```

`papertrail.py` calls the live arXiv and Hacker News APIs.

## Do not

- Do not run either script without those flags. Without them it writes into `/var/www/papertrail`, the user's Obsidian vault and the gitignored `pool_state.json` beside the script.
- Do not add a cron job or timer, and do not point Caddy back at `/var/www/papertrail`. The reader replaced this feed.
- `item_id` is `sha1(url)[:12]`, a contract shared with InfoGain (`infogain/contracts.py`). Do not change it.
