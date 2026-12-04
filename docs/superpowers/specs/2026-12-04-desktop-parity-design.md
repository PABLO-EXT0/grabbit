# Desktop parity with the Android app, for 1.0

Bring the filters and everyday comforts of the Android app to the desktop.

## Picked by the user

- Layout: a filter row of status chips (with counts), Type, Site and Search above the
  existing table; click Name, Size or Added to sort; "Active first" and total speed below.
- Extras: clicking the "finished" notification opens the file; pause on metered networks;
  gentle page downloads (2 at once, 5 s apart, H.264/AAC preferred).
- Retry a page download that was refused with HTTP 410.

Not picked: thumbnails, date headings, a sidebar.

## Builder's calls

- File actions: rename (extension kept), delete with "also delete the file" (off), copy
  link, open source page, download again, pause all, resume all, clear completed.
- "Add" takes many pasted links and a quality, down to audio only.
- A pasted link without a known extension is looked at first: a web page goes to yt-dlp,
  anything else downloads as before.
- A page download is named after the video's title unless a name was given.
- A refused fragment fails the download instead of leaving a hole in the video.
- Metered detection uses Qt's QNetworkInformation; no platform code of our own.
- Not on desktop: share sheet, built-in browser, long-press selection.
