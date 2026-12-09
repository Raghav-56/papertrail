# PaperTrail

PaperTrail builds two arXiv feeds from cs.AI, cs.CL, cs.LG and cs.SE using only the standard library:

- **Daily feed:** papers submitted yesterday that pass a keyword-score threshold (top 10). If none pass, it shows an empty-state message.
- **Monthly value pool:** a rolling 30-day pool ranked by keyword score plus Hacker News engagement. It decays daily and tracks rank movement between runs.

Hacker News stories never appear as items on their own. They feed the pool's value signal, and they fill the daily feed only when arXiv is unreachable.

## Run

```bash
python3 papertrail.py     # fetch, update pool_state.json, write daily.json/pool.json + vault digest
python3 render_site.py    # render index.html, pool.html, archive + dated editions, papertrail.json
```

Both scripts default to the production paths. Override them for local runs:

| Script | Flag | Default |
|---|---|---|
| `papertrail.py` | `--vault-dir` | `~/raghav/Raghav-obsidian/Notes/Digests` |
| | `--web-dir` | `/var/www/papertrail` |
| | `--pool-state` | `pool_state.json` beside the script |
| | `--today YYYY-MM-DD` | today |
| `render_site.py` | `--out-dir` | `/var/www/papertrail` |
| | `--vault-dir` | `~/raghav/Raghav-obsidian/Notes/Digests` |

Suppressed item ids and interest keywords come from the InfoGain hub. The hub directory defaults to the sibling `../infogain`; set `INFOGAIN_DIR` to use another location. If either file is missing, PaperTrail applies no suppression and uses its built-in keywords.

`item_id` is `sha1(url)[:12]`, the same contract as `infogain/contracts.py`. A test compares the two when the hub checkout is present.

## Test

```bash
python3 -m unittest discover -s tests -v
```

Every network call in the tests is mocked, and all output goes to temporary directories. GitHub Actions runs the suite on Python 3.11 and 3.13.
