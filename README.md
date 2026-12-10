# YouTube Playlist RSS Feed

This repository turns a YouTube playlist into an RSS 2.0 feed. RSS `pubDate`
values use the time YouTube reports that a video was added to the playlist,
not the video's original publication date.

## Files

- `playlist_to_rss.py` — retrieves playlist entries, maintains history, and
  generates `feed.xml`.
- `playlist_state.json` — created by the script; preserves entries already
  discovered, including videos later removed from the playlist.
- `.github/workflows/update-feed.yml` — runs hourly and deploys the feed.

## 1. Configure the playlist

In `playlist_to_rss.py`, set `PLAYLIST_ID` near the top. It is the value after
`list=` in your YouTube playlist URL.

## 2. Create a YouTube API key

In Google Cloud Console, create/select a project, enable **YouTube Data API
v3**, and create an API key. Restrict the key to YouTube Data API v3. Do not
put the key in the Python file or commit it to the repository.

## 3. Create a GitHub repository

Create a repository and upload the files from this folder, preserving the
`.github/workflows/update-feed.yml` path.

For the simplest setup, use a public repository. The feed will be publicly
accessible. Your YouTube playlist remains unlisted, not private: anyone who
obtains its playlist link can view it.

If you already tested the script locally and have `playlist_state.json`,
upload that file too. This preserves history collected during local tests.
Otherwise, the first workflow run initializes history from the playlist's
currently available entries.

## 4. Add the API key as a GitHub secret

In the repository, go to **Settings → Secrets and variables → Actions →
New repository secret**.

- Name: `YOUTUBE_API_KEY`
- Value: your YouTube API key

The workflow supplies it to Python as an environment variable. It is not
stored in the repository.

## 5. Enable GitHub Pages

Go to **Settings → Pages** and set **Build and deployment → Source** to
**GitHub Actions**.

## 6. Run the workflow

Open **Actions → Update YouTube playlist RSS feed → Run workflow**. Wait for
the workflow and deployment to finish successfully.

The workflow also runs automatically once an hour, at 17 minutes past the
hour UTC. GitHub may delay scheduled runs during busy periods.

Your feed URL will be:

`https://YOUR_GITHUB_USERNAME.github.io/YOUR_REPOSITORY_NAME/feed.xml`

The landing page will be:

`https://YOUR_GITHUB_USERNAME.github.io/YOUR_REPOSITORY_NAME/`

## Notes

- Updates are hourly, not instant.
- Scheduled workflows run from the repository's default branch.
- Previously discovered entries are retained if videos are removed later.
- If YouTube does not provide an addition timestamp for an entry, the script
  reports an error rather than silently using the video's original publication
  date.
- An API key is sufficient for public and unlisted playlists. Do not use this
  setup for a private playlist.
