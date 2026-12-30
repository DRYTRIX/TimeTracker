# Closed test on Google Play

Package: `com.timetracker.mobile`. Every release has a signed `app-release.aab` among its files.

## 1. Tester group

1. Create a Google Group, for example `timetracker-testers`. Let anyone on the web join it.
2. Play Console → TimeTracker → Testing → Closed testing → Testers → Google Groups: add the group's address.

## 2. Upload

1. Download `app-release.aab` from the GitHub release and upload it to the closed testing track.
2. The version code comes from `mobile/pubspec.yaml` and must be higher than any earlier upload. `scripts/bump_version.py` raises it.

## 3. App content

| Form | Answer |
|------|--------|
| App access | Sign-in needed: tap "Try the demo", or use the demo's address and sign-in from the README |
| Privacy policy | `https://timetracker.drytrix.com/privacy` (must cover the app) |
| Location | Precise, only while the app is in use, for clocking in and out inside a set area |
| Foreground service | Type "data sync": shows the running timer and keeps it in step with the server |
| Full-screen intent | "Still working?" question after a period without activity |
| Screenshots | See "Screenshots" in `mobile/README.md` |

## 4. Look for testers

Set the group's join page on the web app and restart it:

```
TESTER_GROUP_URL=https://groups.google.com/g/timetracker-testers
```

`/testers` now explains the steps, Android browsers get a banner and the footer links to the page. Remove the variable to stop.

Do this only after Google has approved the test: before that, the invitation link gives an error.

Google asks new personal developer accounts for 12 testers who stay in the test for 14 days in a row before the app can go to production.
