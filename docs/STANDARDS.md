# Engineering standards

- Write small, clear functions with one purpose and expressive names. Delete unused code. Comment the why.
- Don't add an abstraction until two real cases need it.
- Use typed models where data enters or leaves the system.
- Use plain code for dates, duplicates, budgets, state and permissions. Use models for summarizing and writing.
- Make time, random IDs, network clients and storage replaceable in tests.
- Store times with a timezone. Test calendar rules across daylight saving changes.
- A test of a rule about money, publishing, privacy or lost work must fail when the rule is gone. `tools/break_rule.py` shows whether it does.
- Test behaviour, not implementation. Include bad input, timeouts, retries, duplicates and partial data.
- A mock proves our side of a contract. It never proves that a live service works, so say which was tested. Let a stand-in fail the way the real client does, with the same error, and give what the real one gives.
- Pin tools and lock dependencies.
- Log only what a stranger may read: counts, durations, statuses and public IDs. Never log source text, drafts, links to private files or tokens.
- Check the destination in code before sending anything. Never take it from scraped text or model output.
