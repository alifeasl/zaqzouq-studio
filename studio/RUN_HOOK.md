# Starting a production pass without the control room
A pushed commit that changes something under `studio/` and has `[run]` in its message starts one production pass
(the workflow only watches `studio/**`, the workflow file and `web/selftest/**`). `[selftest]` runs the control room's
acceptance test against the real store; `[yt-check]` checks the YouTube link; `[yt-upload-test]` uploads one 2-second
PRIVATE test clip, and only after the token is proven to belong to the Zaqzouq channel.
