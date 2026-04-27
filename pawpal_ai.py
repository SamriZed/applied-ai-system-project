"""
PawPal's own AI chatbot — no external API needed.

How it works:
  1. A set of (question, answer) training pairs covers common pet care topics.
  2. At startup, TF-IDF converts every training question into a numeric vector.
  3. When a user sends a message, the same vectorizer converts it and we find
     the training question with the highest cosine similarity.
  4. If the best score clears a confidence threshold we return that answer;
     otherwise we return a friendly fallback.
  5. Answers may contain {pet_name} / {pet_type} placeholders that the caller
     fills in from session state so every reply feels personal.
"""

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# ---------------------------------------------------------------------------
# Training data  (question, answer)
# {pet_name} and {pet_type} are replaced at response time with real values.
# ---------------------------------------------------------------------------
TRAINING_DATA = [
    # ── Feeding ──────────────────────────────────────────────────────────────
    (
        "how often should i feed my dog",
        "Most adult dogs do well with 2 meals a day — morning and evening. "
        "Puppies under 6 months usually need 3 meals. Keep portions consistent "
        "and avoid free-feeding to maintain a healthy weight.",
    ),
    (
        "how often should i feed my cat",
        "Adult cats can be fed 2 times a day. Many cats also graze well on "
        "measured portions left out, but scheduled meals help you track appetite "
        "changes that can signal health issues early.",
    ),
    (
        "what food should i give my pet",
        "Look for food where a named protein (chicken, salmon, beef) is the first "
        "ingredient. For {pet_type}s, choose food labeled 'complete and balanced' "
        "by AAFCO. Avoid artificial preservatives, excessive fillers, and anything "
        "with 'by-product meal' as the main protein.",
    ),
    (
        "how much water does my pet need",
        "{pet_name} should always have access to fresh, clean water. A general "
        "rule is about 1 oz of water per pound of body weight per day. Refresh "
        "the bowl at least once daily and wash it every few days.",
    ),
    (
        "can dogs eat fruits and vegetables",
        "Yes — safe options include carrots, blueberries, watermelon (seedless), "
        "green beans, and apple slices (no seeds). Avoid grapes, raisins, onions, "
        "garlic, and avocado — these are toxic to dogs.",
    ),
    (
        "can cats eat human food",
        "Cats are obligate carnivores, so plain cooked chicken or fish is fine as "
        "an occasional treat. Avoid milk, onions, garlic, chocolate, grapes, and "
        "anything caffeinated. Never give raw fish regularly — it depletes thiamine.",
    ),
    (
        "what foods are toxic to dogs",
        "Keep these away from {pet_name}: chocolate, grapes and raisins, onions, "
        "garlic, xylitol (sugar-free gum/candy), macadamia nuts, alcohol, and "
        "raw yeast dough. Even small amounts of some of these can be dangerous.",
    ),
    (
        "how do i know if my pet is overweight",
        "Run your hands along {pet_name}'s ribs — you should feel them easily "
        "without pressing hard, but not see them. From above, there should be a "
        "visible waist. If ribs are hard to feel and the waist is gone, it's time "
        "to talk to your vet about a diet plan.",
    ),

    # ── Exercise & Walking ────────────────────────────────────────────────────
    (
        "how much exercise does a dog need",
        "Most adult dogs need 30–60 minutes of exercise per day, split into at "
        "least 2 walks. High-energy breeds (huskies, border collies) may need 2 "
        "hours. Senior dogs and flat-faced breeds (bulldogs, pugs) need gentler, "
        "shorter outings.",
    ),
    (
        "how often should i walk my dog",
        "Aim for at least 2 walks a day for {pet_name} — morning and evening works "
        "well for most dogs. Mid-day breaks are a bonus. Puppies need shorter, more "
        "frequent outings to reinforce toilet training.",
    ),
    (
        "how do i exercise my cat",
        "Cats need about 15–30 minutes of active play daily. Use wand toys, laser "
        "pointers, or crinkle balls to trigger their hunting instinct. Multiple short "
        "5–10 minute sessions work better than one long one.",
    ),
    (
        "signs my dog is not getting enough exercise",
        "Watch for: destructive chewing, excessive barking, hyperactivity indoors, "
        "pulling hard on the leash, or weight gain. {pet_name} may also seem restless "
        "or anxious. Increasing daily walks usually fixes these within a week or two.",
    ),
    (
        "can i walk my dog in hot weather",
        "Check the pavement — if it's too hot for your hand after 5 seconds, it's "
        "too hot for {pet_name}'s paws. Walk early morning or after sunset in summer. "
        "Always bring water, watch for heavy panting, and head home if your dog slows "
        "down or seems distressed.",
    ),
    (
        "how far can i walk my dog",
        "A healthy adult dog can walk 3–5 miles comfortably. Build up gradually — "
        "don't jump to long distances. Puppies shouldn't walk more than 5 minutes per "
        "month of age (e.g. 20 min for a 4-month-old) to protect developing joints.",
    ),

    # ── Grooming ─────────────────────────────────────────────────────────────
    (
        "how often should i brush my dog",
        "Short-haired dogs: once a week. Medium or long-haired dogs: 3–4 times a week "
        "to prevent mats. Breeds like golden retrievers or huskies that shed heavily "
        "benefit from daily brushing during shedding season.",
    ),
    (
        "how often should i brush my cat",
        "Short-haired cats manage mostly on their own but enjoy a weekly brush. "
        "Long-haired cats (Persians, Maine Coons) need daily brushing to prevent "
        "painful mats and reduce hairballs.",
    ),
    (
        "how often should i bathe my dog",
        "Most dogs need a bath every 4–6 weeks. Dogs with skin conditions or those "
        "that spend time outdoors may need more frequent baths. Over-bathing strips "
        "natural oils and can cause dry, itchy skin.",
    ),
    (
        "how often should i bathe my cat",
        "Cats rarely need baths — they groom themselves. If {pet_name} gets into "
        "something sticky or smelly, or has a skin condition, a bath with cat-safe "
        "shampoo is fine. Never use human or dog shampoo on cats.",
    ),
    (
        "how to trim my pet nails",
        "Use pet nail clippers and cut just the curved tip, avoiding the pink 'quick' "
        "inside. If you nick the quick it bleeds — have styptic powder ready. Trim "
        "every 3–4 weeks. If you hear clicking on hard floors, it's time.",
    ),
    (
        "how to clean my dog ears",
        "Use a vet-approved ear cleaner and cotton balls — never cotton swabs deep "
        "in the canal. Gently wipe the visible part of the ear weekly. Signs of "
        "infection: redness, smell, head shaking, or scratching at ears.",
    ),
    (
        "how often should i brush my pet teeth",
        "Daily brushing is ideal; even 3 times a week makes a big difference. Use "
        "pet toothpaste (never human — xylitol is toxic). Dental chews and water "
        "additives help between brushings.",
    ),

    # ── Health & Vet ─────────────────────────────────────────────────────────
    (
        "how often should my pet see the vet",
        "Puppies and kittens: every 3–4 weeks until 16 weeks for vaccines. Adults: "
        "once a year for a wellness check. Senior pets (7+ years): twice a year. "
        "Regular checkups catch problems before they become expensive.",
    ),
    (
        "what vaccines does my dog need",
        "Core vaccines for dogs: rabies, distemper, parvovirus, adenovirus (DHPP). "
        "Non-core but common: bordetella (kennel cough), leptospirosis, Lyme. Your "
        "vet will recommend a schedule based on {pet_name}'s lifestyle and location.",
    ),
    (
        "what vaccines does my cat need",
        "Core vaccines for cats: rabies, feline herpesvirus, calicivirus, panleukopenia "
        "(FVRCP). Indoor cats still need core vaccines. Your vet may also recommend "
        "FeLV (feline leukemia) depending on {pet_name}'s risk.",
    ),
    (
        "signs my pet is sick",
        "See a vet if {pet_name} shows: loss of appetite for more than 24 hours, "
        "vomiting or diarrhea more than twice, lethargy, difficulty breathing, "
        "sudden weight loss, excessive drinking or urinating, or any lumps. Trust "
        "your gut — you know your pet best.",
    ),
    (
        "when is it an emergency for my pet",
        "Go to an emergency vet immediately for: difficulty breathing, seizures, "
        "suspected poisoning, severe bleeding, inability to urinate (especially cats), "
        "collapse, or pale gums. Don't wait for a regular appointment in these cases.",
    ),
    (
        "how do i keep my pet from getting fleas",
        "Use a vet-recommended monthly flea prevention (topical, oral, or collar). "
        "Treat all pets in the home at the same time. Wash {pet_name}'s bedding "
        "weekly and vacuum frequently — flea eggs live in carpet, not just on pets.",
    ),
    (
        "how do i know if my pet has fleas",
        "Look for: scratching more than usual, small black specks in the fur (flea "
        "dirt), hair loss, pale gums (severe infestation), or visible tiny jumping "
        "insects. Comb {pet_name} with a flea comb over white paper to spot flea dirt.",
    ),
    (
        "should i spay or neuter my pet",
        "Spaying/neutering prevents unwanted litters, reduces certain cancers, and "
        "can calm some behavioral issues. Most vets recommend it at 6–12 months, "
        "though large breeds may benefit from waiting until 12–18 months. Ask your "
        "vet what's right for {pet_name}.",
    ),

    # ── Behavior & Training ───────────────────────────────────────────────────
    (
        "how do i potty train my dog",
        "Take {pet_name} outside first thing in the morning, after every meal, after "
        "naps, and before bed. Use a consistent spot and a cue word. Reward immediately "
        "after they go. Accidents inside? Clean thoroughly with an enzyme cleaner — "
        "leftover scent invites repeat accidents.",
    ),
    (
        "how to stop my dog from barking",
        "First identify the trigger — boredom, alerting, anxiety, or attention-seeking. "
        "Don't shout (it sounds like joining in). Teach 'quiet' by rewarding silence. "
        "Ensure {pet_name} gets enough exercise and mental stimulation — a tired dog "
        "barks less.",
    ),
    (
        "how to stop my dog from pulling on the leash",
        "Stop walking the moment {pet_name} pulls — movement is the reward. Wait for "
        "slack in the leash, then continue. A front-clip harness gives you more control "
        "while you train. Consistency matters more than the tool you use.",
    ),
    (
        "how do i stop my cat from scratching furniture",
        "Provide tall, stable scratching posts near the furniture {pet_name} targets. "
        "Cats scratch to stretch and mark territory, so posts need to be at least as "
        "tall as the cat fully stretched. Use double-sided tape on the furniture "
        "temporarily to redirect them.",
    ),
    (
        "how do i introduce a new pet to my existing pet",
        "Keep them separated for the first few days so they can smell each other under "
        "the door. Swap bedding to share scents. Do short, supervised face-to-face "
        "meetings in a neutral space. Feed them on opposite sides of a closed door. "
        "Take it slow — rushing causes lasting tension.",
    ),
    (
        "how do i crate train my dog",
        "Make the crate a positive place with treats and toys inside. Never use it as "
        "punishment. Start with short periods while you're home, then gradually extend. "
        "A rule of thumb: puppies can hold it for their age in months plus one hour.",
    ),
    (
        "my cat is not using the litter box",
        "Rule out a medical issue first — pain when urinating often causes litter box "
        "avoidance. Then check: is the box clean (scoop daily, full change weekly), "
        "is it private enough, is there one box per cat plus one extra, and is the "
        "litter type something {pet_name} likes?",
    ),

    # ── Scheduling & PawPal ───────────────────────────────────────────────────
    (
        "how do i add a task in pawpal",
        "Enter the task name, duration in minutes, and priority in the Tasks section, "
        "then click 'Add task'. PawPal automatically infers a morning, afternoon, or "
        "evening time window from the task name. You can also edit or delete tasks "
        "using the ✏️ and 🗑️ buttons.",
    ),
    (
        "what does priority mean in the schedule",
        "Priority tells PawPal which tasks to protect when time is tight. High-priority "
        "tasks are scheduled first. If a high-priority task can't fit, you'll see a "
        "warning. Medium and low tasks fill in around them.",
    ),
    (
        "what is a time window in pawpal",
        "A time window (morning / afternoon / evening) tells PawPal when a task should "
        "happen. Morning is 6 AM–noon, afternoon noon–5 PM, evening 5–9 PM. PawPal "
        "guesses the window from the task name — 'morning walk' → morning, "
        "'dinner' → evening.",
    ),
    (
        "how do i block out busy time",
        "Check 'I have work or a busy window' in the Availability section, set the "
        "start and end times, then click 'Add busy window'. PawPal will skip those "
        "hours when scheduling. You can add multiple windows and clear them any time.",
    ),
    (
        "what does utilization percentage mean",
        "Utilization shows how much of your available time is filled by scheduled tasks. "
        "100% means every available minute is used. Over 100% means you've added more "
        "tasks than time allows — remove a task or increase your available time.",
    ),
    (
        "how do i schedule tasks for multiple pets",
        "Create each pet using the Pet Information section and add tasks to each one. "
        "When you generate a schedule, PawPal builds a schedule for the current pet "
        "and checks for time conflicts with your other pets, flagging which tasks can "
        "be done together and which need separate time.",
    ),
    (
        "what does the AI context box do",
        "The AI context notes let you tell PawPal things like 'I wake up at 7 AM' or "
        "'I need to finish tasks by 8:30 AM'. PawPal reads these to set your day's "
        "start time and cap the morning free block so tasks aren't scheduled past that.",
    ),

    # ── General Care ─────────────────────────────────────────────────────────
    (
        "how do i pet-proof my home",
        "Secure loose wires and cables, lock away cleaning products and medications, "
        "remove toxic plants (lilies for cats, sago palm for dogs), block off small "
        "gaps behind appliances, and put latches on low cabinets. Get down to pet "
        "level and look at the space from their point of view.",
    ),
    (
        "how long do dogs live",
        "Most dogs live 10–13 years. Small breeds often live 14–16 years; giant "
        "breeds average 7–10 years. Genetics, diet, exercise, and regular vet care "
        "all influence lifespan.",
    ),
    (
        "how long do cats live",
        "Indoor cats typically live 13–17 years; some reach their 20s. Outdoor cats "
        "average 10–12 years due to hazards. Good nutrition, vet care, and keeping "
        "{pet_name} indoors or in a safe enclosure maximizes longevity.",
    ),
    (
        "how do i keep my pet mentally stimulated",
        "Rotate toys so they feel new, use puzzle feeders at meal times, teach new "
        "tricks (dogs learn at any age), set up window perches or bird feeders for "
        "cats, and vary your walk routes. Even 10 minutes of training a day tires "
        "{pet_name} more than an hour of wandering.",
    ),
    (
        "how do i travel with my pet",
        "Use a well-ventilated carrier your pet is comfortable in before the trip. "
        "For cars, a secured crate or seat belt harness is safer than loose in the "
        "back seat. Pack food, water, a familiar blanket, and any medications. "
        "Research pet-friendly accommodations in advance.",
    ),
    (
        "how do i reduce my pet stress and anxiety",
        "Stick to a consistent daily routine — predictability is calming. Provide a "
        "safe retreat space {pet_name} can go to alone. Thundershirts can help during "
        "storms. For severe anxiety, talk to your vet about behavioral therapy or "
        "medication options.",
    ),
    (
        "how do i help my pet in hot weather",
        "Never leave {pet_name} in a parked car. Provide shade and fresh water at all "
        "times. Walk dogs early morning or after sunset. Watch for heatstroke signs: "
        "heavy panting, drooling, glazed eyes, vomiting. Cool them with cool (not "
        "cold) water and get to a vet quickly if symptoms appear.",
    ),
    (
        "how do i help my pet in cold weather",
        "Short-haired, small, or elderly pets feel the cold quickly — consider a coat "
        "for outdoor time. Wipe paws after walks to remove ice-melt chemicals. "
        "Check outside water bowls to make sure they haven't frozen. Keep {pet_name} "
        "indoors overnight when temperatures drop low.",
    ),
]

_FALLBACK_RESPONSES = [
    "I'm not sure about that one! Try asking about feeding, exercise, grooming, "
    "health, or how to use PawPal's scheduling features.",
    "That's a bit outside what I know. Your vet is the best source for medical "
    "questions, and I'm always here for pet care routine and scheduling help.",
    "I don't have a great answer for that yet. You could try rephrasing — for "
    "example, ask about walking, feeding, grooming, or scheduling tasks in PawPal.",
]


class PawPalAI:
    """TF-IDF similarity model trained on pet care Q&A pairs."""

    CONFIDENCE_THRESHOLD = 0.12

    def __init__(self):
        questions = [pair[0] for pair in TRAINING_DATA]
        self.answers = [pair[1] for pair in TRAINING_DATA]
        self.vectorizer = TfidfVectorizer(ngram_range=(1, 2), stop_words="english")
        self._question_matrix = self.vectorizer.fit_transform(questions)

    def respond(self, user_message: str) -> tuple[str, float]:
        """Return (answer_template, confidence_score)."""
        user_vec = self.vectorizer.transform([user_message.lower()])
        scores = cosine_similarity(user_vec, self._question_matrix)[0]
        best_idx = int(np.argmax(scores))
        # Clamp for floating-point edge cases like 1.0000000000000002.
        best_score = max(0.0, min(1.0, float(scores[best_idx])))
        if best_score < self.CONFIDENCE_THRESHOLD:
            fallback = _FALLBACK_RESPONSES[best_idx % len(_FALLBACK_RESPONSES)]
            return fallback, best_score
        return self.answers[best_idx], best_score
