# Desktop activity autotracker: privacy note

The TimeTracker desktop app has an optional **activity autotracker** that can note which app and window you are working in, so you can review that activity later and turn it into time entries. This page explains what it does and does not do with your data. For the technical design, see [DESKTOP_ACTIVITY_AUTOTRACKER.md](design/DESKTOP_ACTIVITY_AUTOTRACKER.md).

## Default behavior

The autotracker is **off by default**. Nothing is sampled until you turn on **Enable local activity sampling** in the desktop app's **Settings** and save. To stop sampling you should turn it off again and save.

## What it records

At each sample interval (60 seconds by default, 15 seconds at the minimum) it records:

- the name of the app in the foreground
- the title of the active window
- a timestamp, how long that window has been active, and whether you were idle

Window titles can contain sensitive details such as document names, web page titles, or names of people. Use exclusions (below) for anything you do not want recorded.

## What it does not record

- No screenshots or screen recording
- No keystrokes (no keylogging)
- No clipboard contents or file contents

## Where the data lives

Samples are stored **only on your computer**, in a file named `activity-samples.json` in the desktop app's user data folder. The file is plain JSON, readable only by your user account. It is not encrypted beyond your operating system's own file permissions, so rely on disk encryption if you need that.

Nothing is sent to the TimeTracker server unless you set up syncing.

## Exclusions

In Settings you can list apps or title text to skip, one per line (for example `1Password` or `banking`). A rule matches if it appears anywhere in the app name or window title, ignoring upper and lower case. When a window matches, **nothing is recorded** for it.

## Retention and deleting your data

- Samples older than the retention period (14 days by default) are removed automatically while the tracker is running.
- **Purge local samples** in Settings deletes everything stored locally right away.
- If you turn the tracker off, samples already stored stay on disk until you purge them.

## Syncing is separate and optional

By default samples never leave the local file. If you turn on **Push samples to localhost ActivityWatch**, new samples are sent to an [ActivityWatch](https://activitywatch.net/) server at `127.0.0.1:5600` (your own computer). Idle samples are not sent. The host and port are configurable, so only point them at a server you trust.

Activity reaches your TimeTracker server only through the ActivityWatch connector configured there. It then appears as pending activity for you to review. Nothing becomes a time entry without that review.

## Logging

Window titles are not written to the application's logs. Setting the environment variable `TIMETRACKER_DEBUG_ACTIVITY=1` turns on extra diagnostic output for the tracker. Leave it unset unless you are troubleshooting.

## Platform support

- **Windows** and **macOS**: supported.
- **Linux (X11)**: supported when `xdotool` and `xprop` are installed.
- **Linux (Wayland)**: not supported. The tracker may record nothing.