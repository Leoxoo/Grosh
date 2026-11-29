# The catalog ships a color read from card art, never the art

Choosing a catalog card shows each card in its Catalog color, so a list of fifteen American Express cards no longer reads as fifteen rows of gray text. The color is the card's own, not only its bank's: Gold is gold, Platinum is silver and Blue Cash is blue.

The rewards pipeline still never ships card art. When it fetches a card's page, it also notes where the page's likely card images are, and a stage of its own saves them to the uncommitted cache and shows them to the vision model the pipeline already uses. The model picks the image that shows the card and names the card's main color as a hex value, ignoring the logo, chip and text. Reading a color never asks the model about the card's Rules, so cards whose Rules a person already decided on aren't read again for a color. Like every Rule, that color reaches the catalog only after a person accepts or fixes it on the review page, next to the image it came from. It is asked again only when the image it chose changes, or the model does. A card with no accepted color shows its bank's Bank color, which the catalog keeps for each bank by hand.

## Considered options

- **A Bank color only.** Simple, always present and needs no images, but every card from one bank looks the same, and most of the catalog is a few large banks.
- **Ship the card art.** The clearest picture, but the images are the banks' artwork, not facts we verified, and the pipeline's rule is to ship only facts.
- **Compute the color in code (an average or dominant pixel color).** Repeatable, but it can't tell the card from a photo around it, and an average of a gold card with a large logo is a muddy brown. The models the pipeline uses can see images, and a person reviews the result either way.
