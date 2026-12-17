# AI Hiring Momentum

Do job postings show which AI infrastructure companies are speeding up or
slowing down, and in which part of the business?

This project collects the public job boards of Nebius (NBIS), Lambda and Crusoe
every day, sorts roles into operating categories, and compares each company's
hiring growth with its peers in a Streamlit dashboard.

![Weekly brief showing the company ranking and flagged changes](docs/dashboard.png)

*Dashboard on collected data through December 16, 2026.*

## What the data shows

Open roles, from snapshots collected July 14 to December 16, 2026:

| Company | Mid-July | Early September | Mid-December |
|---|---:|---:|---:|
| Nebius | 335 | 377 | 327 |
| Crusoe | 333 | 383 | 251 |
| Lambda | 41 | 81 | 112 |

- **Lambda more than doubled its open roles** while the two larger companies cut back.
- **Crusoe's pullback was broad.** Open roles fell 23% in the last four weeks.
- **Nebius cut commercial roles hardest.** They fell from 60 in early September
  to 18, while capacity roles stayed about flat (160 to 161).

These are changes in public postings. A posting that disappears may have been
filled, cancelled or reposted.

## How it works

1. **Collect.** A daily job pulls each company's public Greenhouse or Ashby
   board into SQLite, with retries, backups and source-health checks.
2. **Classify.** Roles are sorted by job title, then by department if the title
   has no match. Descriptions are ignored because company boilerplate repeats
   phrases like "data center" in every posting.
3. **Compare.** For each week, the model measures four-week growth against the
   median of the *other* companies, so a company never dilutes its own benchmark.
4. **Flag.** A change is flagged only if it is large, differs from peers, is
   unusual for that company, and has at least eight growth readings behind it.
   Increases must also persist for two weeks; decreases must show more roles
   removed than added.

The ranking weights are judgment calls, not fitted values:

| Operating layer | Weight | | Score component | Weight |
|---|---:|---|---|---:|
| Capacity | 45% | | Growth vs. peers | 35% |
| Utilization | 30% | | Company's own history | 25% |
| Commercial | 25% | | Acceleration | 20% |
| | | | Persistence | 10% |
| | | | Data quality | 10% |

## Limitations

- **Three companies.** Each "peer median" is the midpoint of two others, so one
  company's move can shift the whole comparison.
- **Five months of data.** That is too short to separate trends from seasonality.
- **Small counts.** Lambda had 11 commercial roles in December, so a few
  postings can produce a large percentage change.
- **Keyword classification.** Some titles are misfiled or land in "Other."
  Accuracy has not been measured against hand labels.
- **No proven predictive value.** The Research Lab tab has tools for testing
  hiring signals against returns and revenue. Nothing here establishes that the
  signal predicts either one.
- **SEC data needs care.** The fundamentals collector does not separate annual
  from quarterly figures.

This is a research project, not investment advice.

## Run it

Tested on Python 3.13.

```powershell
py -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python self_test.py          # checks the model on synthetic data
python robust_pipeline.py    # collects today's snapshot
streamlit run app.py
```

The repository does not include collected data, so a new install needs about five
weeks of daily runs before growth figures appear and about 12 weeks before
anything can be flagged.

Optional settings for email reports and SEC data are in `.env.example`. To
schedule daily collection on Windows, run `install_windows_task.ps1`.

## Code guide

| File | Purpose |
|---|---|
| `robust_pipeline.py`, `collectors.py`, `ats.py`, `jobs.py` | Daily collection |
| `classify.py`, `config.py` | Role categories, thresholds and weights |
| `relative_monitor.py` | Peer comparison, flags and ranking |
| `research_model.py`, `analytics.py` | Forecast and return tests |
| `app.py`, `trader_reports.py` | Dashboard and email reports |

Built with AI assistance (Claude).

My role:
I wanted to know whether job postings say anything about a company's expansion, revenue, or stock performance.

Companies: I started with Nebius because it is publicly traded, mainly an AI infrastructure business, and has a public job board. Data center growth takes people, so hiring seemed like a plausible early signal. I added Lambda and Crusoe to show whether Nebius was hiring faster or slower than similar companies. Both are private, so they can't be used to test stock returns.
Signals: I split roles into capacity (building), utilization (running) and commercial (selling), because a total count hides which part is growing. Some roles count in more than one group.
Weights: The ranking uses 45% capacity, 30% utilization and 25% commercial. Claude proposed the split, and I kept it because I expected capacity hiring to come first. I never tuned it against returns.
Collection: I collected snapshots on 129 of 156 days from July 14 to December 16, 2026.
Testing: As of November, daily changes in Nebius's total postings had almost no relationship with its next five days of returns (correlation 0.03, 74 observations). Postings for a new UK site appeared five months after it was announced. I found no evidence of a predictive signal, but one stock over four months can't rule one out. The category signals and the ranking haven't been tested against returns.
AI use: Claude helped debug (e.g. found a classification bug that had put nearly every role in one category) + write code and assisted in running tests. 
