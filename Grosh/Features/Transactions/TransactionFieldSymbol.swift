/// The icon of each of a transaction's fields: the same on the Add Transaction form and on a transaction's details, so
/// the two read alike.
enum TransactionFieldSymbol {
    static let wallet = "wallet.pass"
    static let amount = "banknote"
    static let category = "tag"
    static let card = "creditcard"
    static let note = "note.text"
    static let date = "calendar"
    static let event = "calendar"
    /// Only on a transaction's details: the form's With field names itself instead.
    static let with = "person.2"
}
