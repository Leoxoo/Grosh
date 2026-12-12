import SwiftUI

extension TransactionSearch {
    /// `text`, searching each change typed into it, the search before it stopping. A search field binds to it, so the
    /// search starts with each change however many come in one frame, with nothing watching the text.
    func searching(_ text: Binding<String>) -> Binding<String> {
        Binding {
            text.wrappedValue
        } set: { [self] newValue in
            text.wrappedValue = newValue
            typed(newValue)
        }
    }
}
