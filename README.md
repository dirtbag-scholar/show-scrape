# show-scrape

Tracks upcoming shows by artists you follow, finds Bay Area shows you might like, and keeps it all in
subscribable calendars plus a weekly email newsletter (Tuesdays, 6pm Pacific).

It runs free on GitHub Actions. There's no server: the calendars and an archive page are published with
GitHub Pages.

## What it does

1. **Collects shows** from
   - [The List](http://www.foopee.com/punk/the-list/): Bay Area club and DIY shows
   - Songkick's Bay Area listings, plus each followed artist's Songkick tour calendar
   - Bandsintown, if you add an app id (optional)
   - any iCal feeds you list in `config.yaml`, for salsa venues and promoters
2. **Filters by area**
   - `bay` covers SF, the Peninsula, the East Bay, the South Bay and Santa Cruz, and applies to every show.
   - `anywhere` has no bounds, but only applies to artists tagged `anywhere` in `artists.yaml`.
3. **Sorts each show into a category**
   - **following**: an artist from `artists.yaml` is on the bill
   - **salsa**: matches the salsa keywords or venues in `config.yaml`
   - **discover**: a Bay show by someone you don't follow that scores at least `scoring.min_score`
4. **Scores discovery picks** by:
   - [Last.fm](https://www.last.fm/api) similar-artist match to anyone you follow
   - overlap between the artist's Last.fm tags and `genres.yaml` (`like` adds points, `dislike` subtracts)
   - sharing a bill with an artist you follow, for example opening for them on another night
   
   Each pick says why it was picked, e.g. *"similar to Dirtwire (87%); tags: psybient"*.
5. **Publishes**
   - `docs/following.ics`, `docs/discover.ics`, `docs/salsa.ics` and `docs/all.ics`: calendar feeds, refreshed daily
   - `docs/index.html`: the latest newsletter, plus `docs/newsletters/` with past issues
   - an HTML email each Tuesday at 6pm, plus an optional phone push via [ntfy](https://ntfy.sh)

## Setup (about 10 minutes)

1. **Use this repo.** Fork it, or click *Use this template*.
2. **Edit your taste**
   - `artists.yaml`: artists you follow. Add `tags: [anywhere]` to a handful you'd travel for.
   - `genres.yaml`: genres you like or dislike. This can stay empty; discovery then relies on similarity and shared bills.
   - `config.yaml`: area cities, sources, scoring weights and newsletter timing.
3. **Add secrets** under *Settings → Secrets and variables → Actions*:

   | Secret | Needed for | Notes |
   |---|---|---|
   | `LASTFM_API_KEY` | discovery | free at <https://www.last.fm/api/account/create> |
   | `SMTP_USER` / `SMTP_PASSWORD` | email | for Gmail, use an [app password](https://myaccount.google.com/apppasswords) |
   | `NEWSLETTER_TO` | email | comma-separated addresses |
   | `SMTP_HOST` / `SMTP_PORT` | email (optional) | default `smtp.gmail.com` / `465` |
   | `NEWSLETTER_FROM` | email (optional) | defaults to `SMTP_USER` |
   | `NTFY_TOPIC` | push (optional) | install the ntfy app and subscribe to the same topic |
   | `BANDSINTOWN_APP_ID` | extra source (optional) | |

4. **Turn on Pages:** *Settings → Pages → Deploy from a branch → `main` / `/docs`*.
5. **Run it once:** *Actions → shows → Run workflow* (set newsletter to `always` to get a test email).
6. **Subscribe to the calendars.** In Google Calendar, go to *Other calendars → From URL* and paste
   `https://<you>.github.io/show-scrape/following.ics` (and `discover.ics`, `salsa.ics`).
   Google refreshes subscribed calendars every few hours.

## Adding artists in bulk

Export your Spotify followed artists or liked songs as a CSV with [Exportify](https://exportify.app), then run:

```bash
pip install -r requirements.txt
python -m showfinder import-artists ~/Downloads/liked.csv
python -m showfinder import-artists favourites.txt --tag anywhere   # one name per line
```

The command never duplicates an artist that's already listed, and it keeps existing tags.

## Schedule

`.github/workflows/shows.yml` runs:
- **daily at ~5:20am Pacific** to refresh the calendars
- **Tuesday 6pm Pacific** to send the newsletter

GitHub cron only runs in UTC, so the newsletter job fires at both 01:02 and 02:02 UTC on Wednesday. The script sends once, on
the first run at or after 18:00 Pacific, so daylight saving is handled. GitHub can delay scheduled runs by a few
minutes. It also pauses schedules in public repos after 60 days without commits, but the workflow's own daily
commits keep it active.

## Running locally

```bash
pip install -r requirements.txt pytest
pytest
LASTFM_API_KEY=... python -m showfinder run --newsletter always --dry-run   # writes docs/preview.html
```

## Being a good citizen

The scraper waits between requests (`request.delay_seconds`), caches lookups in `data/cache.json` and
identifies itself with a User-Agent. The List is run by one volunteer, so please keep
`sources.thelist.max_pages` modest and don't run it more than daily.
