# Grosh

A personal finance tracker for one person: where their money sits, what they spent it on, and which card they paid with.

## Language

### Where money lives

**Wallet**:
A place the user's money is held: a checking or savings account, cash, or a brokerage. Its balance is always the sum of its transactions dated today or earlier.
_Avoid_: Account, bank

**Total**:
The combined balance of every unarchived wallet marked "include in total".
_Avoid_: Net worth, all accounts

**Wallet selector**:
The control at the top of the Transactions tab and the Report that picks whose transactions they show, the Total or one wallet, and names that selection's balance today. Opening it lists the Total and every unarchived wallet, each with its balance.
_Avoid_: Total menu, Total button

**Archived wallet**:
A wallet the user no longer uses: left out of the Total and the pickers, but keeping its full history.

**Starting balance**:
The money a wallet already held when it was added, recorded as its first transaction and always excluded from report.
_Avoid_: Initial deposit, opening balance (that's a period term)

**Card**:
The payment card an expense was made with, recorded so the user can reconcile against that card's statement. A Card is only a label the user manages like a category: it holds no balance, carries no debt, and never changes any wallet's balance.
_Avoid_: Payment method, credit account

**Card kind**:
Debit (spends straight from its wallet, no statement) or Credit (has a statement and is paid off in full).

**Paying wallet**:
The wallet a Card belongs to or is paid off from. A Card is only offered on that wallet's transactions.

**Card image**:
A photo of the physical card, cropped to a credit card's proportions and shown in place of the Card's symbol. A Card with an image takes its color from the image's average color.
_Avoid_: Card photo, card picture

**Statement date**:
The optional day a Credit card's statement closes, or the month's last day when the month is shorter. A **statement period** runs from the day after one statement date through the next.

### Transactions

**Transaction**:
One dated movement of money into or out of one wallet, filed under one category.
_Avoid_: Entry, record, item

**With**:
The people a transaction involved, such as who the user ate with or who a Loan was given to. A transaction can be with several Persons, except a Loan or Debt, which is with exactly one. Typing a name in With makes the Person or reuses the one who has that name, ignoring case.
_Avoid_: Member, payee

**Person**:
Someone a transaction involved: a name with an optional phone, a hidden flag and the date they were last used. People and places are the same thing, so a restaurant is a Person too. A Person can be linked to an entry in the user's Contacts, which keeps their name and phone up to date (ADR-0009).
_Avoid_: Contact (that is the entry in the Contacts app a Person may be linked to), member, payee

**Previous**:
The section of the With menu that lists every Person who isn't hidden, the one used most recently first. Choosing a Person in With makes them the most recent.

**Hide**:
Swiping a name in Previous and choosing Hide leaves that Person out of Previous. Their name and their place on every transaction stay, so history never changes, and typing their name in With again brings them back.
_Avoid_: Delete, archive (archived is for wallets and Cards)

**Event**:
A named occasion a transaction belonged to, such as a trip or a wedding.
_Avoid_: Trip, tag

**Category**:
What a transaction was for. Its category type decides whether the amount adds to or subtracts from the wallet.

**Category type**:
Expense, Income, or Debt/Loan. Expense and Income categories are the user's own; Debt/Loan categories are fixed. The app also keeps categories of its own, such as Starting balance, that are never offered in a picker.

**Parent category** / **Subcategory**:
Categories nest at most two levels deep (e.g. Bills & Utilities → Phone Bill). A transaction may be filed under either level.

**Merge**:
Moving every transaction from one category (or Card) into another, then removing the first.

**Locked category**:
A category the app itself depends on (the transfer pair, Other Income, Other Expense, the four Debt/Loan categories, Starting balance and Reimbursement). It can't be deleted or merged.

**Hidden category**:
A category removed from the picker that keeps its history.
_Avoid_: Inactive, archived (archived is for wallets and Cards)

**Loan**:
Money the user lent to someone else and expects back.
_Avoid_: Debt (that's the other direction)

**Debt**:
Money the user borrowed from someone else and owes back.
_Avoid_: Loan (that's the other direction)

**Debt Collection**:
Money received back against a Loan.

**Repayment**:
Money paid back against a Debt.

**Outstanding**:
How much of a Loan or Debt has not yet been collected or repaid.
_Avoid_: Balance (that word belongs to wallets)

**Settled**:
A Loan or Debt with nothing outstanding, whether it was paid in full or forgiven. Settling never changes the original transaction; anything paid beyond what was owed is ordinary income or expense, which never needs a Card.

**Forgive**:
Settling whatever is still outstanding on a Loan or Debt without any money moving and without adding any transaction. The Loan or Debt is marked **Forgiven** on the day, with an optional note, and can be un-forgiven. The forgiven amount counts in reports as income (a forgiven Debt) or expense (a forgiven Loan) on that day, and never changes any wallet's balance. An Expected reimbursement is forgiven the same way, but as it never counted in a balance or report, forgiving it changes neither.

**Forgiven**:
The mark a forgiven Loan, Debt or Expected reimbursement carries: how much was forgiven, and when. The Loan or Debt's detail tells the whole story, such as borrowed $250, repaid $200, forgiven $50.

**Reminder date**:
The day a Loan or Debt is due, or the day an Expected reimbursement reminds the user to ask for the money. The user gets a notification that day at 09:00, and the Home bell lists it from then until it is settled.
_Avoid_: Alarm, deadline

**Transfer**:
Money moved between two of the user's own wallets, shown as two linked transactions: an Outgoing transfer and an Incoming transfer. A transfer is never income or spending.
_Avoid_: Move, payment

**Linked transactions**:
Transactions that belong together and are shown to each other as "Related transactions": the two halves of a transfer, the parts of a Split, a Loan or Debt and what is recorded against it, or an Expense and its paybacks into other wallets. Which of the four a link is, its kind, is stored with it (ADR-0012). Editing one transfer half offers to update the other.
_Avoid_: Connected, paired

**Split**:
Dividing one Expense or Income transaction into several real transactions, one per part, so the user can match a statement that charged it in pieces or file the pieces under different categories. The transaction the user splits from keeps its identity and always shows what is left, while each new part takes its own amount, category, day, note, With and Event; every part shares the wallet and Card. The total is free to change: if the parts no longer add up to the original, the wallet's balance moves by the difference. The parts are Linked transactions but independent: editing one never touches the others, and **Undo split** merges them back into one. Transfers, Balance adjustments, Starting balances, Loans, Debts and their payments, forgiven ones and Scheduled occurrences can't be split.
_Avoid_: Divide, break up

**Reimbursement**:
Money someone paid back against an Expense, kept as an entry on that Expense (an amount, a day and an optional note) and never as a transaction of its own. An Expense can have any number. Its **net** is its amount plus its Reimbursements, shown on its row as `= +3` beside the original amount; the net lands in the Expense's own wallet, on the Expense's own day. The net, not the original amount, counts in balances, the transaction list and every report; only a Card's statement and Card filter total still use the original amount, because that is what the Card was charged. While the net is below zero it counts as Spent under the Expense's own category; at zero it counts as nothing; above zero the Expense counts nothing as Spent and the extra counts as Income under Other Income. Money paid back into a different wallet than the Expense's is not an entry on the Expense but a real transaction in that wallet, a **Reimbursement into another wallet** (ADR-0010): dated the day it was received, filed under the locked Reimbursement category, linked to the Expense like the halves of a Transfer, and counted in its own wallet's balance and report as money in. The Total list hides it and the Expense shows its net there, counting only what was paid into wallets included in the Total; the Expense's own wallet shows the full amount with a note of what was reimbursed to which wallet. The Total report counts the Expense net of those, and a single wallet's report counts only what happened in it. Splitting an Expense that has Reimbursements asks which part each belongs to. See **Expected reimbursement** for the part of an Expense someone is yet to pay back.
_Avoid_: Repayment (that is money paid back against a Debt), refund (that is money back from the seller), payback

**Expected reimbursement**:
The part of an Expense that one Person is yet to pay back ("Owes me"), made with + Owes me on each Person chosen in With, with an optional amount: left blank it is an open amount, shown as `?`, and left out of totals and flagged ("+1 open"). It is a record of its own beside the Expense and never changes any wallet's balance, the transaction list or any report; the Expense stays at its full amount until money comes back. It is listed in Debts & Loans with its own detail, goes to Recently Deleted and back with its Expense, and an edit to the Expense that would break it (making it Income, taking the Person out of With, costing less than what is owed) is refused. It has a Reminder, on by default for a week after the Expense. Record payment turns what comes back into a Reimbursement (or, into another wallet, a Reimbursement into another wallet); an expectation with an amount closes itself once payments cover it, and an open amount is closed by hand. **Forgive** marks it Forgiven and settled, with no accounting effect (ADR-0004, ADR-0010).
_Avoid_: IOU, split bill, Loan (that is money lent outside an Expense)

**Show by people**:
The way Debts & Loans lists one row per Person instead of one per Loan, Debt and Expected reimbursement; **Show by Loan/Debt** is the list as it was, and the choice is remembered. A row shows what the Person owes the user (their Loans plus their Expected reimbursements, combined) and what the user owes them (their Debts) apart, never netted and one amount per currency; an Expected reimbursement with no amount is flagged ("+1 open") and left out of both. People with something outstanding come first, then a Settled section; a hidden Person is listed while anything is outstanding with them. Opening a Person lists their Loans, Debts and Owes me, each opening its own detail (ADR-0009, ADR-0010).
_Avoid_: Contacts list, address book

**Text them**:
Texting a Person about what is owed, from the Text button on their row in Show by people (shown while anything is outstanding with them) or from the "Text them" action on a reminder notification. It prepares a message naming the outstanding amount in the app's money formatting, which the user sends themselves; nothing is ever sent for them. When the Person has a number and the device can text, it opens the Messages compose sheet to that number (the linked contact's current one while the contact resolves, otherwise the Person's stored phone), and the user taps Send. Otherwise, with no number or where texting is unavailable (the simulator, an iPad without Messages), the message is copied or shared.
_Avoid_: Nudge, chase

**Balance adjustment**:
A transaction that records the difference between a wallet's recorded balance and its real balance. Its category is the reason (interest earned, stock sold, fees, lost transactions), and it counts in reports like any other transaction. It never needs a Card.
_Avoid_: Correction, reconcile

**Excluded from report**:
A flag that removes a transaction from income and spending statistics. It never removes the transaction from any balance.
_Avoid_: Hidden, ignored

**Recently Deleted**:
Where deleted transactions, Recurring transactions and wallets wait for 30 days before they are removed for good. A deleted wallet goes in with all its transactions and Recurring transactions as one item and is restored with them. Until then everything can be restored, and nothing in it counts in any balance or report.
_Avoid_: Trash, recycle bin

**Delete** / **Archive**:
Archiving a wallet keeps it in place but out of the Total and the pickers, and pauses its Recurring transactions. Deleting a wallet, a transaction or a Recurring transaction moves it to Recently Deleted. A Card or category can only be deleted while it has no transactions; otherwise it is merged away or retired (a Card is archived, a category hidden).

**Search**:
Finding transactions across all time and every wallet, archived ones included, by what was typed: words in the note, Event and category, or an amount. The wallet, Card and the people With a transaction aren't searched: the filters narrow by those, on the same Search screen, which Home and the Transactions tab both open. Every word typed has to be found; one or two letters only at the start of a word, so "g" doesn't find every note with "shopping" in it. A result found only in its Event, which its row doesn't show, says so under the row: "Event: Paris trip". Besides what was typed as it is, search also finds a bank written in a note by its short name ("bofa", "amex"), a word typed with a typo ("headphnes"), and words close in meaning ("earbuds" for "headphones"), in the device's languages and those the notes are written in: its **non-exact matches**. It never finds less than the text typed as it is would.
_Avoid_: Lookup, query

**Show non-exact matches**:
The switch over search results that lists the non-exact matches too, saying how many there are. It starts on; turned off, the list holds only what was typed, by day, and nothing when nothing holds what was typed.
_Avoid_: Fuzzy search, smart search

**Search with Apple Intelligence**:
A setting, off at first, under Settings → Search. While it is on, each search also asks Apple Intelligence, on the device, for words a person may have written for what was typed ("latte" or "Starbucks" for "coffee"), in any language the notes are written in, and lists what those find as non-exact matches once the answer comes; until then the results say it is asking. It isn't asked about fewer than three letters. Where the device can't run Apple Intelligence, or it is off or not ready, the switch is dimmed with the reason (ADR-0018).
_Avoid_: AI search, smart search

### Recurring transactions

**Recurring transaction**:
A schedule that makes a transaction on each of its due days: a name, an amount, a wallet, a category, a Kind, how often it repeats, and when it ends. It is not itself a transaction and counts in no balance or report.
_Avoid_: Template, standing order, subscription (that is one Kind)

**Kind**:
What sort of Recurring transaction it is, kept apart from its category: Bill, Subscription, Purchase or Regular. Every category has a default Kind, Regular unless the user changes it. A subcategory follows its parent's default until the user sets its own, and then keeps it whatever the parent does later.
_Avoid_: Type (that is Category type), section

**Occurrence**:
One due day of a Recurring transaction. An occurrence dated after today is **Scheduled** and shown in Future as a row that is not yet a transaction. On its day it becomes a transaction.

**Bill**:
A Kind for payments that are sure to happen but whose amount is not. A Bill can be marked "amount varies": its transactions start as an **Estimated** amount, the average of the category's recent transactions, and the user is reminded a few days later to enter the real one.

**Estimated**:
The mark on a transaction made by a varying Bill until the user confirms or edits its amount. It counts in balances and reports like any transaction.

**Subscription**:
A Kind for payments with no planned end. It can carry an optional icon, cropped by the user from a screenshot, used for it in place of the category symbol.

**Purchase**:
A Kind for something bought and paid off over time, with an optional total price and a progress of how much has been paid.

**Attached transaction**:
A transaction that belongs to a Recurring transaction, whether it made the transaction itself or the user attached an existing one. The Recurring transaction lists them all.
_Avoid_: Linked (that is Linked transactions)

### Time

**Period**:
The span of time the transaction list or the Report is showing: a month by default. The transaction list also offers Future; the Report never does.

**Time range**:
How long each period of the transaction list or the Report is: a day, week, month (the default), quarter or year; all time; or a custom range of days. Only Future and the transaction list's custom range reach past today.

**Current period**:
The period of the chosen time range that holds today, so This month by default, or Today, This week, This quarter or This year. The list opens on it and again whenever the time range changes. It is never Future.
_Avoid_: This month (that is only its name when the time range is a month)

**Opening balance** / **Ending balance**:
The balance at the start and at the end of a period.

**Future**:
The period holding every transaction dated after today.

**Nearby transactions**:
On a Credit card's statement view, the transactions from the two days before the statement period begins and the two days after it ends, listed together under "Around this statement" and shown muted because they are not part of it. They never count in the statement total unless the user adds one for the moment they are looking.

### Reports

**Month graph**:
Home's card with a Spent tab and an Income tab, each naming its month's total so far. The tab shown draws the running total of its month as a line beside a gray line to compare it with and, for the current month, a dotted line for what the Recurring transactions will still add. Every month is laid out as 0–100% of its length, so months of different lengths line up. A strip of months along the card's top, under a "Reports" header with See reports, from the month of the first transaction that counts through this month, picks the month both tabs show; it opens on this month.
_Avoid_: Report this month

**Spent**:
Money going out in a period: its Expense-category transactions that count in the report (net of their Reimbursements), less refunds, plus what was forgiven on Loans. Its counterpart, **Income**, adds up Income-category transactions and what was forgiven on Debts. The Month graph counts the wallets in the Total; the Report counts the Wallet selector's choice.
_Avoid_: Expenses, Expense (that is a Category type)

**Report**:
The full-screen summary opened from Home's Month graph: for the Wallet selector's choice and a period, its opening and ending balances, its Net income and its Category report. Its period never reaches past today.

**Net income**:
Income less Spent for a period: what came in less what went out, not counting transfers, Starting balances, Loan and Debt payments, or anything excluded from report.

**Category report**:
The Report's card splitting Income and Spent into their parent categories, as donuts. The largest categories the donut has room for each get a slice and an icon on a leg to the middle of it; the rest share one Everything else slice. How many get their own depends on the donut's size: every icon must stay near its slice, and every slice must be clearly wider than its leg.

**Breakdown** / **Trend**:
The two views of Income or Spent details: Breakdown lists the parent categories with their shares, and Trend bars each Step of the period.

**Everything else**:
The one slice of a Category report donut that holds every parent category too small, or too crowded, for a slice of its own. It needs room for its own leg too: while it is too thin, the next smallest category joins it, but never the largest. When everything but the largest is still too thin, it has no icon.

**Step**:
One bar or row of Net income and Trend: a day, week, month, quarter or year of the period, cut at the period's edges and at today. A Day or Week range splits into days, a Month into weeks, a Quarter or Year into months, and All time or a custom range by its length.

**Average**:
The gray line a Month graph tab compares its period with unless Last year is on: the mean of the running totals of up to three complete periods of the same length before the period shown. On Home the period is a month; on the Income and Spent details' comparison card it is a week, month, quarter or year. Periods before the one holding the first transaction that counts are left out; a later one with nothing that counts is zero.

**Last year**:
The gray line a Month graph tab shows in place of the Average while its "vs last year" switch is on: the same month 12 months before the month shown. It is there only when that month holds something that counts for the tab; otherwise the switch is greyed out and the tab shows the Average, keeping the switch as it was. One switch serves both tabs, remembered between launches.

**Daily average**:
A period's total divided by the days it covers: through today in the current period, every day of a past one. Income and Spent details show it, except on the Day range.

**Expected by month end**:
On the Income and Spent details the same line reads "Expected by week end", "quarter end" or "year end".
Today's total on a Month graph tab plus what the Recurring transactions still have due through the period's last day: what the month ends at if nothing unscheduled is spent or earned. The graph's projection is not a Scheduled row: it takes every Occurrence left in the month, and changes no balance, report or transaction.

### Rewards catalog

**Rewards catalog**:
The file of known credit cards and what each earns (`rewards-catalog.json`), built outside the app from issuers' pages and shipped with it. A Card can be linked to a **Catalog card**, one entry in it; the Card stays the user's label.
_Avoid_: Card database, rewards data

**Catalog version**:
Which Rewards catalog the app ships, shown as a major number and a minor number with two digits at least: 1.01, 1.02 … 1.99, 1.100. The minor number goes up by one each time the published catalog changes; the major number goes up only when the developer decides, and the minor number then starts again (2.01). It is shown under the list of catalog cards and in Settings.
_Avoid_: Format version (that is the file's shape, which an older app may not read), catalog date

**Bank color**:
A bank's brand color, kept by the Rewards catalog for each bank that has cards in it (American Express blue, Bank of America red). A bank without one is gray.
_Avoid_: Brand color, issuer color

**Catalog color**:
A Catalog card's color: the main color of its card art, as a person reviewed it, or else its bank's Bank color. Choosing a catalog card shows it, and a Card added from a Catalog card starts with the Palette color nearest to it, which the user can change. Linking a Card that already exists, or Change catalog card, never changes the Card's color. The card art itself is never shipped (ADR-0017).
_Avoid_: Card art color, brand color

**Palette color**:
One of the named colors a wallet, category or Card can be (red, orange … blue, indigo … gray), stored by name so it follows the system's colors in light and dark mode. A Catalog color is any color; a Card added from a Catalog card takes the Palette color nearest to it.
_Avoid_: Theme color, color option

**Rule**:
One rate a Catalog card earns and where: a rate, the catalog categories it covers, and any cap, requirement, dates or tier. Every Rule carries its **Quote**, the issuer's sentence that states it, word for word from the page.
_Avoid_: Offer, benefit, reward

**Catalog category**:
One of the catalog's fixed spending categories (dining, groceries, gas, ...), the words issuers use. It is not a Grosh Category: the app maps the user's Categories to catalog categories.
_Avoid_: Category (that is the user's)

**Base rate**:
The rate a Catalog card earns on everything no other Rule covers (the catalog category Everything else).
_Avoid_: Flat rate, default rate

**Bonus**:
A Rule that earns more than the Base rate on some purchases. A **Rotating bonus** covers categories the issuer changes each **Quarter** (a calendar quarter), usually after the cardholder activates it; a **Tier boost** is extra earned only by members of a relationship tier (Bank of America's Preferred Rewards).

**Bonuses add up**:
A Catalog card whose Bonuses are each on top of its Base rate, so a purchase two Bonuses cover earns the Base rate plus what each adds over it (Freedom Flex dining in a dining quarter: 1% + 4% + 2% = 7%). A purchase one Bonus covers earns that Bonus's own rate, which already holds the Base rate (Freedom Flex travel through Chase Travel: 5%, not 1% + 4%). Off by default; a person turns it on for each card. Otherwise a purchase earns the best single rate.
_Avoid_: Stacking (fine in conversation, but not the switch's name)

**Paid with**:
The wallet, app or payment service a Rule's rate needs, such as Apple Pay or PayPal. A Rule with no category earns on any purchase paid that way; it is never the Base rate.
_Avoid_: Wallet rate

**Merchants**:
The named stores or brands a Rule applies at. With no category the Rule applies only there; a Quarter rule's Merchants are as well as its categories. A brand is never filed under a category.

**Calendar page**:
A page of its own that gives a Catalog card's quarterly calendar, named by the card and fetched with its page. Discover's is a JSON reply rather than a web page.

**Quarter rule**:
A Rotating bonus dated to one Quarter, with the categories and merchants the calendar names for it. It is read from the calendar, not asked of a model, so it takes its rate, cap and activation from the card's undated Rotating bonus, and it can be accepted or rejected but not fixed.
_Avoid_: Calendar rule, dated rule

**Candidate**:
The Rules read from one card's pages (its own, and its Calendar page if it has one) and not yet reviewed, with the proposals the checks rejected.

**Out of date**:
A Candidate whose Rules were read from page text that is no longer on its card's pages: the parts a model reads (those stating rates, and the Calendar page) have changed since. Only an Out of date Candidate needs extracting again; a page whose menus or scripts changed doesn't make it one, and neither does a new model or prompt.
_Avoid_: Stale, changed (a page can change without its Candidate being Out of date)

**OpenCard**:
A public site of card data (opencardai.com) that the review compares with our Rules, and whose update to a card is a reason to read that card's page again. It is never shipped in the Rewards catalog and never a reason to extract or publish.
_Avoid_: Source, reference catalog

**Decision**:
A person's accept or reject on one Rule, or an accepted fix to it. Only accepted Rules reach the Rewards catalog.
_Avoid_: Approval, verification

### Rewards

**Reward category**:
The kind of purchase a card's rate is for, in the words banks use: Dining, Groceries, Gas, Transit, Everything else and the rest of a fixed list shared by every user. The user can add their own when a card earns on something the list lacks, such as Pet stores; only rates the user enters earn on those.
_Avoid_: Category (that is the user's), catalog category (that is the fixed list as the catalog uses it)

**Rewards as**:
The Reward categories one of the user's Expense categories counts as, such as Café → Dining, or Travel → Travel and Airlines. A purchase in a category that counts as several earns the best rate among them (ADR-0015). A category nobody mapped counts as Everything else, which never sits beside another, and a subcategory follows its parent's until the user sets its own.
_Avoid_: Mapping, link

**Custom card**:
A Card whose rates the user entered themselves because it isn't in the catalog, such as a card from another country.

**Edited rate**:
A rate the user changed, added or removed on a Card linked to the catalog. It takes the catalog's place for that Card alone, while the catalog's other rates keep updating, and can be reset to the catalog's.
_Avoid_: Override, correction

**Change catalog card**:
Linking a Card to a different catalog entry after the bank changed the card's product (an upgrade or downgrade on the same account). The Card keeps its name, image, wallet, Statement date and every transaction; what was set for the old entry (its Edited rates, Activated quarters and Your choice) is removed once the user confirms.
_Avoid_: Upgrade, replace card

**Catalog suggestion**:
What the app sends the developer, with the user's one-time permission, when the user enters a Custom card, an Edited rate or a Reward category of their own: the card and the rates as the user entered them, and never transactions, amounts or the user's own names for things.
_Avoid_: Report, log, feedback

**Activated**:
A rotating quarter's bonus as Grosh counts it: earned on every purchase between the quarter's dates. Banks ask the cardholder to activate each quarter; Grosh shows that, and doesn't ask whether they did.

**Your choice**:
The Reward category the user picked for a rate whose category the cardholder chooses (Customized Cash) or that goes to the top-spend category (Custom Cash). A top-spend rate with no choice goes to the Reward category the Card was used most for in the statement period so far, or the calendar month when the Card has no Statement date.

**Effective rate**:
What a Card earns on a purchase as a share of what was spent: a cash back rate as it is, a points or miles rate times its Point value. Rates are compared and sorted by it everywhere.
_Avoid_: Value, return

**Best Card**:
The tab in the middle of the tab bar that shows the Reward categories the user chose, in the order they chose, each with its Go-to card, or else the unarchived Card that earns the most on it, and that Card's Effective rate with what it Needs. A Reward category no Card earns on shows 0%. Location, the view beside Category at its top, is still to come.
_Avoid_: Rewards tab (Rewards is the section on a Card's page)

**Needs**:
What a rate asks of a purchase beyond its Reward category, shown beside it wherever Cards are ranked: a way of paying ("with Apple Pay"), a store ("at Amazon"), or a quarter the bank asks the cardholder to activate. A rate competes with every other rate as if what it Needs is done; Grosh never records how a purchase was paid. A cap is not a Need. Rewards are informative only: Grosh never counts what a Card earned (ADR-0016).
_Avoid_: Condition, requirement (that is the catalog's word for what a Rule asks)

**Go-to card**:
The Card the user picked for one Reward category on Best Card, shown on its tile in place of the Card that earns the most. The tile is flagged when another Card earns more on it and Needs nothing the Go-to card doesn't. An archived Go-to card, or one with no rate left on the category, gives way to the Card that earns the most.
_Avoid_: Preferred card (Preferred Rewards is a bank's tier), Your choice (that is a rate's chosen category), default card

**Multiplier**:
How a points or miles Card states what it earns: points per dollar, written 3×. A cash back Card has none; its rate is already an Effective rate.
_Avoid_: Points rate

**Point value**:
What one point or mile of a Card is worth in cents, 1¢ unless the user changes it.
_Avoid_: Redemption rate, cents per point

### Feedback

**Keypad**:
The app's own calculator-style pad for typing an amount, the same on every device and in every place an amount is typed. Amounts are typed as written, with the decimal point typed by hand. Whether an amount adds to or subtracts from a wallet comes from its category, never from the Keypad; only a balance, which has no category, can be typed below zero, with a leading minus. It is not the system keyboard that types text such as a Note or a With, or a Card's last four digits.
_Avoid_: Keyboard, numpad

**Success cue**:
The sound and haptic that play together when a new Expense or Income transaction is saved: the picked Chime, with one ending for Income and another for Expense. Editing a transaction, a Transfer, a Loan or Debt, and anything the app makes on its own play none.
_Avoid_: Reward, jingle, celebration

**Chime**:
One of the Success cue's motifs, picked in Settings: Marimba, Glass bells or Bubble pops. All three ship for now, so the user can choose between them on the device itself.
_Avoid_: Sound (a Chime is felt as well as heard), tone, ringtone
