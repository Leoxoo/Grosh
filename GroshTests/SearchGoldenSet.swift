import Foundation
import SwiftData
import Testing
@testable import Grosh

/// A small store of transactions as a person really writes them, and the searches someone would type over it, each
/// with how much every transaction answers it: 3 for what they are looking for, 2 for something they would be glad to
/// see, 1 for something loosely related. Unlisted transactions answer it not at all (0). ``SearchQualityTests`` scores
/// search against it.
@MainActor
struct SearchGoldenSet {
    /// One search and its answers, by transaction key.
    struct Question {
        let text: String
        let answers: [String: Int]
        /// What it tries: exact, typo, short name, related or amount.
        let kind: String
    }

    let fixture: TestStore
    /// Each transaction's key, by its identifier.
    private(set) var keys: [PersistentIdentifier: String] = [:]
    private(set) var transactions: [Transaction] = []

    init() throws {
        fixture = try TestStore()
        let context = fixture.context
        let checking = fixture.checking
        let navyFederal = context.addWallet("Saving (Navy Federal)")
        let wellsFargo = context.addWallet("Wells Fargo Checking")
        let cash = context.addWallet("Cash")

        let catalog = try RewardsCatalogFixture.catalog(cards: [
            RewardsCatalogFixture.card("g-sapphire", "Sapphire Preferred", issuer: "Chase", kind: "points"),
            RewardsCatalogFixture.card("g-customized", "Customized Cash Rewards", issuer: "Bank of America", kind: "cashback"),
            RewardsCatalogFixture.card("g-gold", "Gold Card", issuer: "American Express", kind: "points"),
            RewardsCatalogFixture.card("g-double", "Double Cash", issuer: "Citi", kind: "cashback"),
        ])
        func card(_ name: String, _ entryID: String) throws -> Card {
            let card = try context.addCard(name, paidFrom: checking)
            try card.link(to: try #require(catalog.cards.first { $0.id == entryID }))
            return card
        }
        let sapphire = try card("Sapphire", "g-sapphire")
        let customized = try card("Customized Cash", "g-customized")
        let gold = try card("Gold", "g-gold")
        let double = try card("Double Cash", "g-double")

        var categories: [String: Grosh.Category] = [:]
        func category(_ name: String) -> Grosh.Category {
            if let known = categories[name] { return known }
            let made = context.addCategory("\(name)")
            categories[name] = made
            return made
        }
        let sam = try Person.add(named: "Sam Rivera", in: context)
        let anna = try Person.add(named: "Anna", in: context)

        var keyed: [(Transaction, String)] = []
        var day = CalendarDay(year: 2026, month: 11, day: 30)
        func add(
            _ key: String, _ cents: Int, _ note: String, _ categoryName: String, wallet: Wallet? = nil, card: Card? = nil,
            with: String = "", people: [Person] = [], event: String = ""
        ) {
            let transaction = context.record(
                cents, on: day, in: wallet ?? checking, under: category(categoryName), card: card, note: note
            )
            transaction.withName = with
            transaction.eventName = event
            if !people.isEmpty { transaction.people = people }
            keyed.append((transaction, key))
            day = day.adding(days: -3)
        }

        add("sony", -348_00, "Sony WH-1000XM5 headphones", "Electronics", card: sapphire)
        add("airpods", -249_00, "AirPods Pro earbuds", "Electronics", card: gold)
        add("bose", -129_00, "Bose headset for calls", "Electronics", card: customized)
        add("stand", -24_99, "Headphone stand", "Electronics")
        add("case", -19_99, "Phone case", "Electronics", card: double)
        add("cable", -12_99, "Amazon order: USB-C cable", "Electronics", card: gold)
        add("bluebottle", -6_50, "Coffee at Blue Bottle", "Café", card: sapphire)
        add("beans", -18_00, "Espresso beans", "Groceries", card: customized)
        add("latte", -5_75, "Latte", "Café", people: [anna])
        add("cafe", -4_25, "Flat white", "Café", wallet: cash)
        add("taxi", -42_00, "Taxi to airport", "Transport", card: sapphire)
        add("cab", -18_40, "Cab home", "Transport", wallet: cash)
        add("uber", -23_10, "Uber to the office", "Transport", card: gold)
        add("flight", -312_00, "Flight to Denver", "Travel", card: sapphire, event: "Denver trip")
        add("hotel", -480_00, "Hotel in Denver", "Travel", card: sapphire, event: "Denver trip")
        add("rent", -1_850_00, "Monthly rent", "Rent", wallet: wellsFargo)
        add("deposit", -2_000_00, "Apartment deposit", "Rent", wallet: wellsFargo)
        add("gym", -45_00, "Gym membership", "Health", card: double)
        add("yoga", -20_00, "Yoga class", "Health", wallet: cash)
        add("pizza", -32_50, "Pizza night", "Restaurants", people: [sam])
        add("dinner", -86_86, "Dinner with Sam", "Restaurants", card: customized, with: "Sam Rivera", people: [sam])
        add("sushi", -64_00, "Sushi", "Restaurants", card: gold, people: [anna])
        add("groceries", -132_17, "Groceries for the week", "Groceries", card: customized)
        add("wholefoods", -88_40, "Whole Foods run", "Groceries", card: double)
        add("doctor", -150_00, "Doctor visit", "Health")
        add("pharmacy", -14_30, "Pharmacy refill", "Health", wallet: cash)
        add("electric", -96_12, "Electric bill", "Utilities", wallet: wellsFargo)
        add("internet", -70_00, "Internet bill", "Utilities", wallet: wellsFargo)
        add("movie", -28_00, "Movie tickets", "Entertainment", people: [anna])
        add("concert", -150_00, "Concert tickets", "Entertainment", card: gold)
        add("gift", -60_00, "Birthday gift for Anna", "Gifts", with: "Anna", people: [anna])
        add("paycheck", 3_200_00, "Paycheck", "Salary", wallet: navyFederal)
        add("savings", 500_00, "Moved to savings", "Savings", wallet: navyFederal)
        add("interest", 4_12, "Interest", "Interest", wallet: navyFederal)
        add("refund", 24_99, "Refund from Amazon", "Refunds", card: gold)
        add("parking", -12_00, "Straße parking", "Transport", wallet: cash)
        add("dessert", -9_50, "Crème brûlée", "Restaurants", people: [sam])
        add("bakery", -7_20, "Croissants", "Café", wallet: cash)
        add("tea", -3_80, "Green tea", "Café", card: double)
        add("bus", -2_75, "Bus fare", "Transport", wallet: cash)
        add("train", -38_00, "Train to Boulder", "Travel", event: "Denver trip")
        add("laptop", -1_299_00, "MacBook Air laptop", "Electronics", card: sapphire)
        add("charger", -59_00, "Laptop charger", "Electronics", card: customized)
        add("lunch1", -14_20, "Lunch", "Restaurants", card: double)
        add("lunch2", -12_80, "Lunch with Sam", "Restaurants", with: "Sam Rivera", people: [sam])
        add("lunch3", -16_00, "Lunch", "Restaurants", wallet: cash)
        add("shoes", -110_00, "Running shoes", "Clothing", card: customized)
        add("jacket", -180_00, "Winter jacket", "Clothing", card: gold)
        add("vet", -95_00, "Vet checkup for Milo", "Pets", wallet: wellsFargo)
        add("dogfood", -42_00, "Dog food", "Pets", card: double)
        // Identifiers are kept once saved: a transaction's changes when it is first saved.
        try context.save()
        transactions = keyed.map(\.0)
        keys = Dictionary(uniqueKeysWithValues: keyed.map { ($0.0.persistentModelID, $0.1) })
    }

    /// The searches, each with its answers.
    static let questions: [Question] = [
        Question(text: "headphones", answers: ["sony": 3, "stand": 2, "airpods": 2, "bose": 2], kind: "exact"),
        Question(text: "hedphones", answers: ["sony": 3, "stand": 2, "airpods": 1, "bose": 1], kind: "typo"),
        Question(text: "headphnes", answers: ["sony": 3, "stand": 2, "airpods": 1, "bose": 1], kind: "typo"),
        Question(text: "earbuds", answers: ["airpods": 3, "sony": 2, "bose": 2, "stand": 1], kind: "related"),
        Question(text: "headset", answers: ["bose": 3, "sony": 2, "airpods": 2, "stand": 1], kind: "related"),
        Question(text: "coffee", answers: ["bluebottle": 3, "beans": 2, "latte": 2, "cafe": 1], kind: "related"),
        Question(text: "espresso", answers: ["beans": 3, "latte": 2, "bluebottle": 2], kind: "related"),
        Question(text: "taxi", answers: ["taxi": 3, "cab": 2, "uber": 2], kind: "related"),
        Question(text: "cab", answers: ["cab": 3, "taxi": 2, "uber": 2], kind: "related"),
        Question(text: "laptop", answers: ["laptop": 3, "charger": 2], kind: "exact"),
        Question(text: "lapotp", answers: ["laptop": 3, "charger": 2], kind: "typo"),
        Question(text: "resturant", answers: [
            "pizza": 3, "dinner": 3, "sushi": 3, "dessert": 3, "lunch1": 3, "lunch2": 3, "lunch3": 3,
        ], kind: "typo"),
        Question(text: "bofa", answers: [
            "bose": 3, "beans": 3, "dinner": 3, "groceries": 3, "charger": 3, "shoes": 3,
        ], kind: "short name"),
        Question(text: "bank of america", answers: [
            "bose": 3, "beans": 3, "dinner": 3, "groceries": 3, "charger": 3, "shoes": 3,
        ], kind: "exact"),
        Question(text: "amex", answers: [
            "airpods": 3, "cable": 3, "uber": 3, "sushi": 3, "concert": 3, "refund": 3, "jacket": 3,
        ], kind: "short name"),
        Question(text: "jpm", answers: [
            "sony": 3, "bluebottle": 3, "taxi": 3, "flight": 3, "hotel": 3, "laptop": 3,
        ], kind: "short name"),
        Question(text: "chase", answers: [
            "sony": 3, "bluebottle": 3, "taxi": 3, "flight": 3, "hotel": 3, "laptop": 3,
        ], kind: "exact"),
        Question(text: "nfcu", answers: ["paycheck": 3, "savings": 3, "interest": 3], kind: "short name"),
        Question(text: "navy federal", answers: ["paycheck": 3, "savings": 3, "interest": 3], kind: "exact"),
        Question(text: "wf", answers: ["rent": 3, "deposit": 3, "electric": 3, "internet": 3, "vet": 3], kind: "short name"),
        Question(text: "sam", answers: ["dinner": 3, "lunch2": 3, "pizza": 2, "dessert": 2], kind: "exact"),
        Question(text: "dinner sam", answers: ["dinner": 3, "lunch2": 1], kind: "exact"),
        Question(text: "gift anna", answers: ["gift": 3], kind: "exact"),
        Question(text: "anna", answers: ["gift": 3, "latte": 2, "sushi": 2, "movie": 2], kind: "exact"),
        Question(text: "denver", answers: ["flight": 3, "hotel": 3, "train": 2], kind: "exact"),
        Question(text: "rent", answers: ["rent": 3, "deposit": 2], kind: "related"),
        Question(text: "pizza", answers: ["pizza": 3], kind: "exact"),
        Question(text: "piza", answers: ["pizza": 3], kind: "typo"),
        Question(text: "groceries", answers: ["groceries": 3, "wholefoods": 3, "beans": 3], kind: "exact"),
        Question(text: "grocerys", answers: ["groceries": 3, "wholefoods": 3, "beans": 3], kind: "typo"),
        Question(text: "doctor", answers: ["doctor": 3, "vet": 1], kind: "related"),
        Question(text: "physician", answers: ["doctor": 3], kind: "related"),
        Question(text: "concert", answers: ["concert": 3, "movie": 1], kind: "exact"),
        Question(text: "tickets", answers: ["concert": 3, "movie": 3], kind: "exact"),
        Question(text: "12.99", answers: ["cable": 3], kind: "amount"),
        Question(text: "1299", answers: ["laptop": 3], kind: "amount"),
        Question(text: "strasse", answers: ["parking": 3], kind: "exact"),
        Question(text: "creme brulee", answers: ["dessert": 3], kind: "exact"),
        Question(text: "lunch", answers: ["lunch1": 3, "lunch2": 3, "lunch3": 3], kind: "exact"),
        Question(text: "sneakers", answers: ["shoes": 3], kind: "related"),
        Question(text: "coat", answers: ["jacket": 3], kind: "related"),
        Question(text: "dog", answers: ["dogfood": 3, "vet": 1], kind: "exact"),
        Question(text: "salary", answers: ["paycheck": 3], kind: "exact"),
        Question(text: "electricity", answers: ["electric": 3, "internet": 1], kind: "related"),
    ]
}
