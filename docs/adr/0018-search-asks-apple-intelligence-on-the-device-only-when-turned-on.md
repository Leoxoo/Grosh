# Search asks Apple Intelligence on the device, only when turned on

Grosh is meant for people in many countries, whose notes are written in their own languages, so search has to find "café con leche" for someone who types "coffee", and "earbuds" for "headphones" in Spanish as well as English. Search reads words close in meaning in the device's languages and the languages its notes are written in, from the word meanings the system ships for each language. Those work one word at a time and in one language at a time, and the system has them only for some languages.

With **Search with Apple Intelligence** on, each search also asks the language model on the device (the Foundation Models framework) for words a person may have written for what was typed: other words for it, the things it covers, well-known shops and brands for it, in every language the notes are written in. Those words are looked up in the same index as everything else, and what they find is listed as non-exact matches, so Show non-exact matches turned off hides it. Search lists what it found without them at once and adds what they find when the answer comes, as the model takes far longer than the index; meanwhile the results say it is still asking, and what comes slides in, so nothing appears unexplained. Text of fewer than three letters isn't asked about: it means nothing to the model, and what it suggested for "g" found transactions with no "g" in them. Each text's answer is kept for as long as the app runs, so it is asked once.

The setting is off until the person turns it on, and is dimmed, with the reason, where the device can't run Apple Intelligence, it is off in the system's Settings, or its model is not ready. What is typed never leaves the device. A query the model won't answer finds what search finds without it.

## Considered options

- **Word meanings only, in more languages.** Works on every device and in the time of a keystroke, but can't read a phrase, can't go from one language to another, and knows nothing of shops and brands. It stays as what every device gets.
- **The meaning of whole notes (contextual embeddings).** Reads phrases in many languages, but needs every note's meaning worked out and kept, the models aren't made for finding things, and how well it finds would have to be shown on the golden set first.
- **Ask the model about every transaction as it is indexed.** Would let search find by meaning without waiting at search time, but asking about 16,000 transactions takes hours on a phone.
- **On by default.** More people would find more, but the model takes time and power on each new search, and the person asked to choose it.
