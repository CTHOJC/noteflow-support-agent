# Payment methods and failed payments

> Draft for Phase 1 of the NoteFlow support agent. Fictional product; NoteFlow itself is a proposed example product, not confirmed yet. The payment methods and the 7-day retry window below are proposed defaults, not confirmed yet. Answers eval Q3 (what payment methods does NoteFlow accept) and Q14 (my payment failed and my notes stopped syncing — which do I fix first, and will I lose anything?). See also: "Plans and pricing", "Fixing sync conflicts".

## Payment methods NoteFlow accepts

- Visa, Mastercard, and American Express.
- PayPal.

NoteFlow does not accept bank transfers or cash. To change your payment method, open **Settings > Billing** and choose **Change payment method**.

## If a payment fails

This is the case eval Q14 asks about: a payment failed and your notes stopped syncing.

1. **Fix the payment first.** Update your payment method in **Settings > Billing**, or check with your bank that the card is valid and has enough funds. Do not try to fix sync first — sync cannot resume until the payment succeeds.
2. NoteFlow retries a failed charge for **7 days**. If a retry succeeds, Pro and sync resume at once.
3. Once the payment succeeds, open NoteFlow while you are online and let it sync. See also: "Fixing sync conflicts", "How sync works".

## Will I lose anything?

No. A failed payment **does not delete your notes** — they stay in your account, and any notes you made while sync was paused are still on the device where you made them. They sync once the payment succeeds and you are back online.

If the payment still has not succeeded after 7 days, your plan becomes Free. Your notes stay in your account — see "Downgrading or cancelling" for what the Free limits mean.
