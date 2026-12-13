<img src="Images/icon.png" width="96" alt="Safelink">

# Safelink for Flow Launcher

**Removes tracking parameters from any link and finds a privacy-friendly frontend, without leaving the keyboard.**

[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

A client for the [Safelink](https://github.com/mouadlotfi/safelink) API. Requires **Flow Launcher 2.0+**.

* * *

![Safelink plugin demo](docs/demo.gif)

* * *

## Install

Download `Safelink.zip` from [Releases](https://github.com/mouadlotfi/Flow.Plugin.Safelink/releases), extract it into `%APPDATA%\FlowLauncher\Plugins\Safelink\`, then run `Restart Flow Launcher` inside Flow.

Or let Flow do it:

```
pm install https://github.com/mouadlotfi/Flow.Plugin.Safelink/releases/latest/download/Safelink.zip
```

## Usage

```
sl https://www.youtube.com/watch?v=dQw4w9WgXcQ&utm_source=newsletter
  1. https://www.youtube.com/watch?v=dQw4w9WgXcQ           Enter copies
  2. https://invidious.tiekoetter.com/watch?v=dQw4w9WgXcQ  Enter copies
```

- `Enter` copies a row; `→` / `Shift+Enter` opens the context menu: open in browser, copy the original URL, open Safelink.
- Row 2 only appears when the service has an alternative frontend (YouTube, Reddit, Twitter, …).
- Links without a scheme work: `sl example.com/?utm_source=x` adds `https://` for you.
- A `Safelink: …` row appears instead of a hang when the backend is down.
- Only trackers are stripped. Affiliate tags (Amazon `tag=`) and short links are left alone.

## Settings

`settings` → Plugins → Safelink → **API base URL**. Defaults to the hosted instance at `safelink.mouadlotfi.com`; point it at your own Safelink backend (it must expose `GET /api/alt?url=…`). Resolution order: setting → `SAFELINK_API_BASE` → built-in default.

## Privacy

Cleaned URLs are sent to whichever backend you configure: the public hosted instance unless you self-host. Responses are cached in memory for 5 minutes and nothing is written to disk.

## License

MIT. See [LICENSE](LICENSE).
