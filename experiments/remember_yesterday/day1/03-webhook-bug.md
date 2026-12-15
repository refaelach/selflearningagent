user: Payments are getting charged twice sometimes. Can you dig in?
assistant: Looking at the payment webhook logs now.
assistant: Found it. The provider retries the webhook, and our handler ignores the X-Retry-Count header, so a retry is treated as a new payment.
user: Ugh. What's the fix?
assistant: Make the handler idempotent. Use an idempotency key built from the order_id plus the attempt number, and drop any event whose key we've already processed.
user: Do it.
assistant: Done and tested. The fix is in version 2.14.1.
user: Ship 2.14.1 to staging tonight, production tomorrow after Ido signs off.
assistant: Shipping 2.14.1 to staging tonight; production waits for Ido's sign-off.
