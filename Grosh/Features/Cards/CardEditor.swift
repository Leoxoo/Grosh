import SwiftData
import SwiftUI

/// Adds a Card or edits one: its details, and the rewards catalog card it is. Editing also archives, merges or deletes
/// it.
struct CardEditor: View {
    let mode: EditorMode<Card>
    /// The draft a new Card starts as, such as one linked to the catalog entry the user picked.
    var newDraft = CardDraft.new

    @Environment(\.rewardsCatalog) private var catalog

    var body: some View {
        MadeOnce {
            (
                draft: mode.editing.map { CardDraft($0, catalog: catalog) } ?? newDraft,
                hasTransactions: mode.editing.map { card in
                    Log.store.attempt("Counting a Card's transactions") { try card.hasTransactions() } ?? true
                } ?? false
            )
        } content: { start in
            CardForm(mode: mode, startingDraft: start.draft, hasTransactions: start.hasTransactions)
        }
    }
}

/// The form behind ``CardEditor``, holding the draft from the moment the sheet opens.
private struct CardForm: View {
    let mode: EditorMode<Card>
    /// Whether the Card being edited paid for anything, counted in the store once when the sheet opens. When the
    /// store can't be read it counts as having paid, so nothing is offered on a guess.
    let hasTransactions: Bool

    @Environment(\.dismiss) private var dismiss
    @Environment(\.modelContext) private var context
    @Query(Wallet.unarchived) private var wallets: [Wallet]

    @State private var draft: CardDraft
    @State private var isMerging = false
    @State private var isConfirmingDelete = false
    @State private var isChoosingCatalogCard = false
    /// The catalog card the user picked to change to, while they confirm.
    @State private var changingTo: CatalogCard?
    /// The Point value as typed. The draft takes each change as it is typed, so Save never misses one; text that isn't
    /// a number makes it 0, which the Card rules refuse.
    @State private var pointValueText: String
    @Environment(\.rewardsCatalog) private var catalog
    private let saver = SheetSaver(Strings.Cards.couldntSave)

    init(mode: EditorMode<Card>, startingDraft: CardDraft, hasTransactions: Bool) {
        self.mode = mode
        self.hasTransactions = hasTransactions
        _draft = State(initialValue: startingDraft)
        _pointValueText = State(initialValue: CardRateText.number(startingDraft.pointValueCents))
    }

    /// The Card being edited, until it is merged away or deleted (the sheet may draw once more while closing).
    private var editedCard: Card? {
        guard let card = mode.editing, !card.isGone else { return nil }
        return card
    }

    /// A Card that paid for transactions keeps its paying wallet.
    private var isPayingWalletFixed: Bool { editedCard != nil && hasTransactions }

    var body: some View {
        let check = draft.check
        NavigationStack {
            Form {
                Section {
                    HStack(spacing: 12) {
                        CardMark(
                            image: draft.imageData.flatMap(CroppedPhoto.image(from:)), color: draft.color.color,
                            height: 26
                        )
                        TextField(Strings.Common.name, text: $draft.name)
                    }
                    Picker(Strings.Common.kind, selection: $draft.kind) {
                        ForEach(CardKind.allCases, id: \.self) { kind in
                            Text(kind.title).tag(kind)
                        }
                    }
                    .pickerStyle(.segmented)
                    WalletPicker(title: Strings.Cards.payingWallet, selection: $draft.payingWallet)
                        .disabled(isPayingWalletFixed)
                    TextField(Strings.Cards.lastFourDigits, text: lastFourDigits)
                        #if os(iOS)
                        .keyboardType(.numberPad)
                        #endif
                    PhotoField(shape: .creditCard, data: imageData)
                } footer: {
                    if wallets.isEmpty && draft.payingWallet == nil {
                        Text(Strings.Cards.addWalletFirstFooter)
                    } else if isPayingWalletFixed {
                        Text(CardRuleError.payingWalletHasTransactions.localizedDescription)
                    } else if let problem = check.shownProblem {
                        Text(problem.localizedDescription)
                            .foregroundStyle(.invalid)
                    } else {
                        Text(Strings.Cards.onlyALabelFooter)
                    }
                }

                if draft.offersStatementDate {
                    statementSection
                }

                rewardsSection

                Section {
                    PaletteColorGrid(selection: $draft.color)
                        .disabled(draft.imageData != nil)
                } header: {
                    Text(Strings.Common.color)
                } footer: {
                    if draft.imageData != nil {
                        Text(Strings.Cards.imageColorFooter)
                    }
                }

                if let card = editedCard {
                    manageSection(card)
                }
            }
            .formStyle(.grouped)
            .navigationTitle(mode.isAdding ? Strings.Cards.addCard : Strings.Cards.editCard)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(Strings.Common.cancel) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(mode.isAdding ? Strings.Common.add : Strings.Common.save, action: save)
                        .disabled(!check.passes)
                }
            }
            .onAppear {
                draft.startPaying(from: wallets)
            }
            .sheet(isPresented: $isMerging) {
                if let card = editedCard {
                    CardMergeView(source: card) { dismiss() }
                }
            }
            .sheet(isPresented: $isChoosingCatalogCard) {
                CatalogCardSearchSheet { entry in
                    guard entry != draft.catalogCard else { return }
                    if draft.catalogCard == nil {
                        draft.catalogCard = entry
                    } else {
                        changingTo = entry
                    }
                }
            }
            .confirmationDialog(
                Strings.Rewards.changeTo(changingTo?.name ?? ""),
                isPresented: Binding(get: { changingTo != nil }, set: { if !$0 { changingTo = nil } }),
                titleVisibility: .visible,
                presenting: changingTo
            ) { entry in
                Button(Strings.Rewards.change) { draft.catalogCard = entry }
            } message: { _ in
                if draft.editedRatesRemovedByChange > 0 {
                    Text(Strings.Rewards.changeRemovesEditedRates(draft.editedRatesRemovedByChange))
                } else {
                    Text(Strings.Rewards.changeCatalogCardMessage)
                }
            }
            .onChange(of: pointValueText) {
                draft.pointValueCents = CardRateText.parseNumber(pointValueText) ?? 0
            }
            .failureAlert(saver)
        }
    }

    /// The Card's image, which also sets its color (``CardDraft/setImage(_:)``).
    private var imageData: Binding<Data?> {
        Binding(
            get: { draft.imageData },
            set: { draft.setImage($0) }
        )
    }

    /// The last 4 digits field, which keeps only up to four digits as the user types.
    private var lastFourDigits: Binding<String> {
        Binding(
            get: { draft.lastFourDigits ?? "" },
            set: { draft.setLastFourDigits(typed: $0) }
        )
    }

    private var statementSection: some View {
        Section {
            Toggle(Strings.Cards.statementDate, isOn: $draft.hasStatementDate)
            if draft.hasStatementDate {
                Picker(Strings.Cards.closesOnThe, selection: $draft.statementDayChoice) {
                    ForEach(1...31, id: \.self) { day in
                        Text(CalendarDay.ordinal(day)).tag(day)
                    }
                }
            }
        } footer: {
            if draft.hasStatementDate {
                Text(Strings.Cards.statementDayFooter)
            } else {
                Text(Strings.Cards.addStatementDayFooter)
            }
        }
    }

    /// The catalog card this Card is, opening its preview, with Change catalog card and Unlink, and the Point value of a
    /// points or miles card; or, for a Card not linked yet, Choose Catalog Card.
    private var rewardsSection: some View {
        Section {
            if let entry = draft.catalogCard {
                NavigationLink {
                    CatalogCardPreview(choice: CatalogCardChoice(card: entry, color: catalog.catalogColor(of: entry)))
                } label: {
                    CatalogCardLabel(card: entry, isNoLongerInCatalog: catalog.card(entry.id) == nil)
                }
                Button(Strings.Rewards.changeCatalogCard) { isChoosingCatalogCard = true }
                Button(Strings.Rewards.unlink, role: .destructive) { draft.catalogCard = nil }
                if draft.offersPointValue {
                    LabeledContent(Strings.Rewards.pointValue) {
                        HStack(spacing: 2) {
                            TextField(Strings.Rewards.pointValue, text: $pointValueText)
                                .multilineTextAlignment(.trailing)
                                #if os(iOS)
                                .keyboardType(.decimalPad)
                                #endif
                            Text(verbatim: "¢")
                        }
                    }
                }
            } else {
                Button(Strings.Rewards.chooseCatalogCard) { isChoosingCatalogCard = true }
            }
        } header: {
            Text(Strings.Rewards.rewardsCard)
        } footer: {
            if draft.catalogCard == nil {
                Text(Strings.Rewards.linkFooter)
            } else if draft.offersPointValue {
                Text(Strings.Rewards.pointValueFooter)
            }
        }
    }

    @ViewBuilder
    private func manageSection(_ card: Card) -> some View {
        Section {
            if card.isArchived {
                Button(Strings.Cards.unarchiveCard, systemImage: "tray.and.arrow.up") {
                    saver.save("Changing a card") { try card.unarchive() }
                }
            } else {
                Button(Strings.Cards.archiveCard, systemImage: "archivebox") {
                    saver.save("Changing a card") { try card.archive() }
                }
            }
            Button(Strings.Cards.mergeIntoAnother, systemImage: "arrow.triangle.merge") {
                isMerging = true
            }
            if !hasTransactions {
                Button(Strings.Cards.deleteCard, systemImage: "trash", role: .destructive) {
                    isConfirmingDelete = true
                }
                .confirmationDialog(Strings.Common.deleteNamed(card.name), isPresented: $isConfirmingDelete, titleVisibility: .visible) {
                    Button(Strings.Cards.deleteCard, role: .destructive) { saver.save("Changing a card") { try card.delete() } }
                }
            }
        } footer: {
            if hasTransactions {
                Text(Strings.Cards.archivedMergeFooter)
            } else {
                Text(Strings.Cards.archivedFooter)
            }
        }
    }

    private func save() {
        saver.save("Changing a card") {
            switch mode {
            case .add:
                try Card.create(draft, in: context)
            case .edit(let card):
                try card.update(with: draft)
            }
        }
    }
}
