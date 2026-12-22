# Contributing

Use a synthetic example and the smallest change that reproduces the issue. Keep real profiles, transcripts, device paths, runtime settings and user media out of commits.

## Test locally

```sh
python3 -IS -B test_relay.py
python3 -IS -B test_integration.py
python3 -IS -B test_video_review.py
```

The first suite runs a synthetic Claude executable against temporary profiles. It checks account choice, paused profiles, model identity, tool restrictions, Blender guidance, single delivery, validation and the stdio protocol. The second covers routing examples, installation, rollback, repeatability and a fresh MCP handshake. The last generates synthetic media with FFmpeg and checks sample windows, audio, coverage, timestamps and failure receipts. These checks do not prove access to a paid model or a successful live review.

For an optional local render on a configured Mac, run `prompt-relay render examples/beat.json`. Inspect the result and use `review-video --prepare` on that file. Do not submit a live prompt or send the media as part of CI.

Use Ruff to check and format Python. The code targets Python 3.11. When changing the Blender excerpts, review the entire [public text](relay.md) first, then update the matching digest in `relay.py`. Keep the four host descriptions, [decision planner](plan.py), agent templates and [routing examples](docs/routing.md) in agreement.
