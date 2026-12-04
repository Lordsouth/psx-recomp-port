# Toast fix report

## Changes
- content/dw15_saves.{h,cpp}: new pure `dw15_start_toast(lines)` (nullptr when empty), same strings as before. Strips a leading "card N: ", then `failed` = non-indented, non-"Glimpup Gems", not starting "the content record " (the record-restored note), and containing one of: not converted, nothing converted, cannot be read, could not be, not a memory card, left as it is.
- dw_content.cpp: convert_dw15_saves logs the lines and pushes `dw15_start_toast(lines)` once when non-null.
- content/content_check.cpp: convert-saves prints `toast: <text>` / `toast: none` last.
- tools/test_dw15_saves.py: Case.run() splits the toast line off (self.toast); asserts: gemtech fresh, gemtech second run (none), format-1 hand-back, overwritten, plus a new Gems-wait case (unreadable content record, no backup, after a legacy run).

## Failure-line audit (every push_back in dw15_saves.cpp)
Caught as failures: marker "cannot be read ... nothing converted"; "the 1.5 card cannot be read: nothing converted"; "the stock card cannot be read"; "1.5 card is not a memory card image: left as it is"; "stock card is not a memory card image: nothing converted into it"; "move lists are unknown: nothing converted"; "neither copy ... not converted"; "no free slot: not converted"; "its content record ... cannot be read ...: the card is left as it is"; "its content record could not be written"; "stock card could not be backed up"; "stock card could not be written"; "marker could not be written"; "the report ... could not be written".
Not failures: "-> stock slot N" lines; all "  "-indented details (partner, forgotten techniques, Gems taken from the bag, roster moved/raised, old roster block "left as it is", "1.5 never saved which ..."); every "Glimpup Gems ..." line (handed back / not handed back / wait, incl. "cannot be read"/"could not be written" inside); the record-restored note "the content record X could not be read (...): it was moved to ... and its backup put back" (contains "could not be", excluded by its prefix).
Known edge: "the report ... could not be written" is a failure even if only Gems were handed back (as the spec lists "could not be").

## Verification
- RED: with the new assertions and the old content_check.exe: `RESULT: FAIL 4`.
- GREEN after build: test_dw15_saves.py `RESULT: PASS` (toast lines: gemtech "1.5 saves converted; Glimpup Gems handed back", second run "none", format-1 "Glimpup Gems handed back: see saves/dw15/conversion-report.txt", overwritten "Glimpup Gems not handed back: see conversion-report.txt", unreadable record "Glimpup Gems come at the next start: see conversion-report.txt").
- test_content_check.py: OK (skipped=1). check_mod_collisions.py: OK.
- verify_dw15_saves.py --case gemtech --port 7890: RESULT gemtech: PASS. state.toml md5 9601ce2354f425a964a51923eb474673 unchanged.
