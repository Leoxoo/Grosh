# Logging and signposts

What Grosh says while it runs: `os.Logger` messages to read in Console.app or from the simulator's log, and a signpost interval for Instruments. Both live in `Grosh/Logging/Log.swift`.

## Loggers

One subsystem, `Leoxo.Grosh` (the bundle identifier), and a category per area:

| Category | Logger | Covers |
| --- | --- | --- |
| `Store` | `Log.store` | Saves, fetches and the clean-up at startup. |
| `Import` | `Log.importing` | Import from MoneyLover. |
| `Recurring` | `Log.recurring` | Recurring transactions: making what came due, and saving them. |
| `Reminders` | `Log.reminders` | Scheduling Loan, Debt and Estimated-amount reminders, and saving a Loan's or Debt's reminder day. |
| `Contacts` | `Log.contacts` | Asking for Contacts access and reading contacts for With. |
| `Search` | `Log.search` | Search with Apple Intelligence: a query the model didn't answer, logged as `info`, as the search goes on without it. |

In a `catch`, `Log.store.failed("Saving a transaction", error)`. Where a `try?` dropped the error, `Log.store.attempt("Reading every transaction") { try … } ?? []` gives the same value and logs why it failed. Log only on save, fetch, import and reminder paths, never in a row, a per-transaction loop or anything that runs per frame.

**Levels.** `error` is the store or the system failing, which should never happen, and `tools/check` fails a test run that logs one (`docs/agents/log-check.md`). `info` is a failure the tests exercise on purpose: one of Grosh's own rules refusing a change (an invalid draft, a locked or missing category, a bad import file), or a file the person picked that can't be read. `failed` chooses by the error's type, so a call site does not: an error that conforms to `RuleRefusal` (every Domain rule error) is `info`, anything else, a `StoreError` or `MissingLockedCategory` too, is an `error`. A new rule error conforms to `RuleRefusal`; a new error that means the store is broken conforms to `GroshError` only. `fault` is not used.

**Privacy.** A message names what failed and the kind of error: Grosh's error case, or a system error's domain and code. Never an amount, note, payee, name, account detail or file name, and never an error's message or user info, which can quote the record that failed.

## Reading the log

From a booted simulator, errors and faults:

```
xcrun simctl spawn booted log show --last 10m --style compact \
    --predicate 'subsystem == "Leoxo.Grosh" AND (messageType == error OR messageType == fault)'
```

Add `--info` and drop the `messageType` part to see the `info` messages too, or `AND category == "Import"` to narrow to an area. Write `messageType == error` without quotes.

From a device, in Console.app: select the device in the sidebar, click Start, filter by Subsystem `Leoxo.Grosh` (type it in the search field and pick Subsystem), and turn on Action ▸ Include Info Messages.

## Signposts

`Signpost.performance` is the `Performance` category of the same subsystem, and `Signpost.interval("Name") { … }` runs its work as an interval that begins before it and ends after it, even when it throws. The intervals:

| Interval | Where | Covers |
| --- | --- | --- |
| `Launch` | `GroshApp` | The startup work: `RecentlyDeleted.purgeExpired` and `RecurringTransaction.catchUp`. It runs again each time the app returns to the foreground. |
| `Save transaction` | `TransactionEditor` | The editor's save: validating the draft and saving it to the store, not the Success cue or closing the sheet. |
| `Import CSV` | `MoneyLoverImport` | Deleting the old data, adding the imported rows and saving. |
| `Search` | `TransactionSearch` | Searching every transaction for the text typed, away from the screen, once typing pauses. |
| `Open Home` | `HomeView` | Home appearing, from when SwiftUI reports it to the next turn of the main actor. |
| `Open Transactions` | `TransactionsView` | The Transactions tab appearing, measured the same way. |
| `Open Report` | `ReportView` | The Report appearing, measured the same way. |

A screen's opening is `Signpost.opening`, called from the screen's `onAppear`. SwiftUI builds a screen's body before the screen appears and gives no callback once it is drawn, so the interval leaves out that body pass, where Home, the Transactions tab and the Report read the store. Timing the body as well would need the screen to start its interval from its own body, which takes state.

To see them, choose Product ▸ Profile (⌘I) in Xcode, pick the Time Profiler template, click + and add the os_signpost instrument (Signposts in newer Xcode versions), then record and use the app. Filter the signpost track to subsystem `Leoxo.Grosh`. Select a bar and the Time Profiler's call tree covers only that interval.

A UI test measures one with `XCTOSSignpostMetric(subsystem: "Leoxo.Grosh", category: "Performance", name: "Save transaction")` in `measure(metrics:)`.

To add an interval, wrap the work in `Signpost.interval`. Wrap one save, search or import, never a row, a loop over transactions or anything that runs per frame.

## Written without a Mac

Nothing here has been compiled or run, so the first build and run settle these:

- The `os` calls follow Apple's documented signatures (`Logger(subsystem:category:)`, `info`, `error`, `OSSignposter.beginInterval` and `endInterval`). A call the compiler rejects is in `Log.swift`, where `Signpost.interval` and `Signpost.opening` hand their `StaticString` names on to the signposter, and `opening` ends its interval in a `Task` on the main actor.
- That `log show` prints the `info` messages with `--info` after the fact: the system may keep `info` only in memory.
- The Instruments and Console menu names above, which move between Xcode versions.
