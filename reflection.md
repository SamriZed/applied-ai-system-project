## AI Isn't Just About What Works — It's About What's Responsible

### Limitations and Biases in the System

PawPal's chatbot is only as good as the 65 Q&A pairs it was trained on, which means it reflects the assumptions built into those answers. The advice is written for a general audience and does not account for breed-specific needs, regional differences in veterinary guidelines, or pets with medical conditions. If a user has a senior dog, a rescue animal with trauma, or an exotic pet like a rabbit or bird, the responses may be inaccurate or even harmful. The scheduling engine also assumes a single-owner household with a predictable routine, which may not reflect everyone's reality.

### Could the AI Be Misused, and How Would You Prevent It?

A pet owner who trusts the chatbot's health advice without consulting a vet could delay necessary care. The most realistic misuse is not malicious — it is over-reliance. To reduce this risk, the chatbot should always include a reminder that its advice is general guidance and not a substitute for a licensed veterinarian, especially for health and medication questions. Adding a disclaimer to any response that mentions symptoms, illness, or medication would be a straightforward safeguard.

### What Surprised Me While Testing

The biggest surprise was how confidently the chatbot matched unrelated questions to training answers when the score was just above the threshold. A question like "how do I stop my dog from eating my shoes?" scored low but still returned a grooming answer rather than a fallback, which felt misleading. It made clear that a retrieval-based model does not know what it does not know — it always finds the closest match even when no match is actually good.

### Collaboration with AI During This Project

Working with AI assistance throughout this project felt like having a knowledgeable partner who could write and debug code quickly but occasionally needed correction.

**Helpful suggestion:** When the app was scheduling morning tasks after 5 PM, the AI identified that there were actually multiple independent root causes layered on top of each other — the sort order, a regex matching the placeholder text, and the session state being reloaded on every rerun. Diagnosing all three at once would have taken much longer without that kind of systematic analysis.

**Flawed suggestion:** At one point the AI suggested using `os.replace()` to atomically save the data file, which is standard practice. But on this specific machine with OneDrive syncing the project folder, that call triggered a `PermissionError` that the AI had not anticipated. The fix required understanding the environment — moving the file outside OneDrive entirely — which was something the AI could help implement once the root cause was identified, but could not have predicted on its own.
