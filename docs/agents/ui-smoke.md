# UI smoke walk

`GroshUITests/GroshUITests.swift` (`testWalkEveryScreen`) drives the real app on the 16k store. It launches Grosh, visits every tab and the main screens a user reaches from them, adds an Expense and looks for it on Home. It fails on a crash or a screen that doesn't appear, and the failure names the step and the screen. It checks that screens appear, not how fast: the benchmarks (`GroshTests/PerformanceBenchmarks.swift`) time screens far more steadily than a UI test can. It does measure launch, with `XCTApplicationLaunchMetric`.

## Running it

`tools/check --ui` runs it after the unit tests, then runs `tools/check-logs --ui`, which names the step each logged error happened in (`docs/agents/log-check.md`). On its own:

```
xcodebuild test -scheme Grosh -destination 'platform=iOS Simulator,name=iPhone 17 Pro' \
    -parallel-testing-enabled NO -only-testing:GroshUITests/GroshUITests/testWalkEveryScreen
```

Or click the diamond beside `testWalkEveryScreen` in Xcode. Run it on an iPhone simulator: on iPad the tabs are a sidebar, and the walk looks for a tab bar.

The app makes the store in its launch, before it has a screen, and no screen can be queried until it has one. So the `Launch` step first launches the app with `-GroshUITestStore make`, which makes the store if today's isn't there yet and then quits, and launches it again to open the store. Making the store takes minutes, which is why that quit gets 900 seconds. A CI runner starts from a new simulator, so it makes the store on every run.

## The launch argument

`-GroshUITestStore benchmark` makes the app open the 16k store in place of the user's. Only Debug builds read it (`Grosh/Debug/UITestStore.swift`). `BenchmarkStore` (`Grosh/Debug/BenchmarkStore.swift`), which makes the store for this and for the benchmarks, is compiled into Debug builds only, so the app as shipped carries neither. The benchmarks reach it with `@testable import Grosh`, which works because their build is a Debug build with `-O`.

- The store is `GroshUITest-<yyyymmdd>.store` in the app's temporary directory. It is a file of its own, so the user's store is never opened, and the Expenses the walk adds never reach the benchmarks' copy (`GroshBenchmark-v1.store`). Its history runs up to today, so the first launch of a day makes a new store (with `make`, below) and removes the earlier days' stores.
- Animations are off (`UIView.setAnimationsEnabled(false)`), so the walk never waits on a transition.
- `make` makes the store, if today's isn't there, and quits the app before it shows a screen, so the walk can wait for the quit. Any other value than `benchmark` or `make` stops the app at launch ("No UI test store is called …") rather than opening the user's store.

To look around the 16k store by hand, add `-GroshUITestStore benchmark` under Product → Scheme → Edit Scheme → Run → Arguments, or run `xcrun simctl launch booted Leoxo.Grosh -GroshUITestStore benchmark`.

## Steps

Each step is an activity in the test report. Every screen gets 10 seconds to appear, which only runs out on a hang. The exception is `Launch`: the store gets 900 seconds to be made, and Home 300 seconds to appear.

| Step | What it does |
| --- | --- |
| `Launch` | Launches Grosh with `make`, which makes the 16k store and quits, then launches it on the store and waits for Home. Answers the notifications prompt with Don't Allow: the store has Loan reminders still to come, so a new simulator asks. |
| `Launch → measure` | Launches it five more times under `XCTApplicationLaunchMetric`, then waits for Home. |
| `Home → open` | Home's Total and wallets. |
| `Transactions → open` | The Transactions tab and its list. |
| `Transactions → scroll` | Three swipes down the list. |
| `Transactions → open a transaction` | Taps a row between the list's header and the tab bar, and waits for the Transaction screen. |
| `Transactions → back` | Back to the list. |
| `Best Card → open` | The Best Card tab and its Dining tile. |
| `Budgets → open` | The Budgets tab. |
| `Account → open` | The Account tab. |
| `Wallets → open` | Account → Wallets. |
| `Wallets → open a wallet` | Opens Checking's editor and cancels it. |
| `Recurring → open` | Account → Recurring transactions. |
| `Debts & Loans → open` | Account → Debts & Loans. |
| `Recently Deleted → open` | Account → Recently Deleted. |
| `Home → add an Expense` | The + on Home: Expense, 42 on the Keypad, the category Products (found with the category search), the Card Debit when the suggested wallet needs a Card, a note holding the time, then Save. |
| `Search → find the new Expense` | Opens Search from the Transactions tab's Search button, searches for that note and waits for its row. Found by search, not by swiping the list: XCTest reads every element on each swipe and logs so much in Grosh's process that the system quarantines its log, which fails the log check. |
| `Search → find a payee` | Deletes the note from the search, searches for "Sam" and waits for a "Dinner with Sam". The searches come last, so their keyboard stays up and nothing after them taps a tab. |

`testBestCard`, beside the walk, launches on the same store and works the Best Card tab. Its Cards have no rewards, so every tile shows 0%.

| Step | What it does |
| --- | --- |
| `Launch` | As the walk's. Whichever of the two runs first makes today's store; the other finds it made. |
| `Best Card → open` | The tab, set to Three Columns first in case a run that stopped half-way left one column, and the Dining and Groceries tiles; not Gas, which a run that stopped in the customize step may have left hidden. |
| `Best Card → customize` | Searches Customize → Choose Reward Categories for Gas, as an unchecked row is listed below the checked ones, unchecks it and waits for its tile to go, then checks it again and waits for it to come back. A checked tile goes after the other shown ones, so the first run moves Gas to the end and later runs leave it there. A Gas left unchecked by a run that stopped half-way is checked first. |
| `Best Card → reorder` | Opens Customize → Reorder Reward Categories and checks it lists Gas, a shown tile, and not Hotels, a hidden one. |
| `Best Card → layout` | Picks One Column in Customize, then Three Columns again, waiting for the Dining tile each time. |
| `Best Card → open a tile` | Taps Dining, waits for its screen, and goes back. |
| `Best Card → Location` | Switches to Location, waits for Coming Soon, and switches back. |
| `Best Card → search` | Searches for "Hotels" and waits for its tile, which the starter tiles leave out, and for Dining's to go. It comes last, as its keyboard covers the tab bar. |

The walk logs each step with `os.Logger`, subsystem `Leoxo.GroshUITests`, category `Steps`: `begin <step>` when it starts and `end <step>` when it ends, at the default level (`notice`), with the step name logged `privacy: .public`. `tools/check-logs` parses exactly these two messages, so keep the wording. It tags logged errors with the step names, so keep them short and stable. A new step is named `<Screen> → <action>`.

The walk finds screens by their navigation bar titles and tabs by their names. Three rows of the Add Transaction form carry accessibility identifiers for it, because their labels change with what is chosen: `TransactionEditor.category`, `TransactionEditor.card` and `TransactionEditor.note`. Best Card's tiles are `BestCard.tile.<Reward category id>` (`BestCard.tile.dining`), because their labels name the Card shown, Choose Reward Categories' rows `BestCard.choose.<id>`, and Reorder Reward Categories' rows `BestCard.reorder.<id>`.

## Reading a failure

- `<step>: <screen> did not appear within 10 seconds.` The screen hung, or the title or label the walk looks for changed. The step in `GroshUITests.swift` shows what it looks for.
- `<step>: Grosh is no longer running …` The app crashed, or an uncaught exception ended it. The simulator's crash report is on the Mac in `~/Library/Logs/DiagnosticReports`.
- `Launch: the 16k store was still being made after 900 seconds.` Making the store took longer than that, or the app hung in its launch.
- `Launch: Home did not appear within 300 seconds.` The store opened, but Home did not show: the launch hung, or the screen changed.
- `Failed to get matching snapshots: … kAXErrorServerNotFound`, at any step. XCTest found no running app to query: it had crashed or quit, or it was still in its launch. `tools/check` prints the crash report of a failed UI test. With none written, the app quit or hung without crashing.

## Launch baseline

`Launch → measure` compares the launch's average with a baseline in `Grosh.xcodeproj/xcshareddata/xcbaselines/`, recorded on a Mac16,7 (Apple M4 Pro) with the iPhone 17 Pro simulator on iOS 27.0, Xcode 27.1: 3.45 s, the average of five launches of a Debug build on the 16k store. Two walks on that setup averaged 3.45 s and 2.96 s, so the baseline is the slower of the two, and ordinary noise stays within its 10%. XCTest fails the step when the average is more than 10% over it, or when the five launches spread by more than 10% (relative standard deviation; 2% when it was recorded). A baseline belongs to the Mac and the simulator it was recorded on, so on any other, CI among them, launch is measured and reported but never fails.

To record it again (after a deliberate change to launch, or on a new setup): run the walk in Xcode, open the launch metric's result in the test report and click Set Baseline, or edit `baselineAverage` in the `.plist` beside `Info.plist` to the average of the five measurements the result bundle holds (`xcrun xcresulttool get test-results metrics --path <Grosh.xcresult>`). Commit the change with the before and after.

## On a Mac

The walk has run on a Mac16,7 (Apple M4 Pro) with Xcode 27.1 and the iPhone 17 Pro simulator on iOS 27.0, and on CI (Xcode 26.4, iOS 26.4). With the day's store made, `tools/check --ui --only GroshUITests/GroshUITests` takes about three and a half minutes, build included. Everything the walk looks for, listed in the sections above, was found as written.
