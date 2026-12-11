"""
chat_assistant.py

ChatAssistant: answers plain-English questions about the shop's data.

It is deliberately NOT a large language model. It does three simple, explainable steps:
    1. READ the question: lower-case it, find which items it mentions and which year (if any).
    2. DECIDE what is being asked (the "intent") by counting keyword matches.
    3. ANSWER by calling our own analytics code and writing the numbers into a sentence.

Why this design (for the report):
    - Every number comes from the database, so it cannot invent facts (an LLM can "hallucinate").
    - It runs offline: no data leaves the computer, no API key, no cost.
    - It is deterministic, so it can be unit-tested like any other class.
    - Every answer names the method it used ("source"), so the user can check it.
Its weakness is that it only understands the questions it was built for; anything else gets an
honest "I did not understand" plus suggestions, rather than a made-up answer.
"""

import difflib
import re

from src.churn_monitor import ChurnMonitor
from src.customer_segmenter import CustomerSegmenter
from src.demand_forecaster import DemandForecaster
from src.graph_algorithms import GraphAlgorithms

# Words that must not be mistaken for part of an item name when matching loosely.
STOP_WORDS = {
    "other", "whole", "with", "what", "which", "about", "that", "this", "these", "those",
    "most", "bought", "buy", "buys", "often", "goes", "together", "also", "popular",
    "pair", "pairs", "each", "best", "tell", "have", "many", "much", "how", "does", "the",
    "and", "are", "for", "items", "item", "sold", "sell", "selling", "show", "give", "top",
    "from", "than", "when", "month", "year", "week", "customers", "customer", "people",
}

# intent -> phrases that suggest it. The intent with the most matching phrases wins.
INTENT_WORDS = {
    "help": ["help", "what can you", "what do you do", "how do i use", "examples", "can you do"],
    "greeting": ["hello", "hi", "hey", "good morning", "good evening", "thanks", "thank you"],
    "overview": ["overview", "summary", "how many", "total", "in total", "headline", "numbers",
                 "how big", "dataset", "database", "data set"],
    "top_items": ["top", "most popular", "best selling", "best seller", "bestseller", "popular",
                  "most bought", "favourite", "favorite", "sells the most"],
    "least_items": ["least", "rarest", "unpopular", "least popular", "worst selling", "slowest"],
    "top_pairs": ["pairs", "combos", "combinations", "bought together", "go together",
                  "most often together"],
    "missions": ["mission", "missions", "themes", "groups of items", "clusters", "shopping trips",
                 "meal"],
    "categories": ["categor", "departments", "aisles", "sections", "types of"],
    "busiest": ["busiest", "peak", "quietest", "slowest month", "best month", "worst month",
                "which month", "what month", "which day", "what day"],
    "basket_size": ["basket size", "average basket", "items per basket", "size of a basket",
                    "typical basket", "how big is a basket", "items in a basket"],
    "members": ["members", "loyal", "shoppers", "best customers", "top customers", "who shops"],
    "repeat": ["repeat", "come back", "return", "loyalty", "regulars", "how often do"],
    "forecast": ["forecast", "predict", "next month", "next quarter", "expect", "projection", "future demand",
                 "trend", "rising", "falling", "growing", "declining", "increasing", "decreasing", "stock up"],
    "segments": ["segment", "customer groups", "types of customer", "kinds of customer", "cluster", "customer types"],
    "churn": ["churn", "at risk", "lapsed", "stopped shopping", "losing customers", "stop shopping", "leaving"],
    "lift_meaning": ["what is lift", "what does lift", "explain lift", "lift mean", "what is confidence",
                     "what does confidence", "explain confidence", "what is support"],
}

# words that, next to an item, mean "what goes with it?"
PARTNER_WORDS = ["with", "together", "also", "pair", "goes", "recommend", "alongside", "combo",
                 "partner", "accompany", "complement", "suggest", "along", "same basket", "buy after",
                 "bought after", "often bought", "cross sell", "cross-sell"]
COMPARE_WORDS = ["vs", "versus", "compare", "comparison", "difference", "or", "against", "better",
                 "more popular"]
TIME_WORDS = ["when", "month", "season", "seasonal", "trend", "peak", "time of year", "winter",
              "summer", "spring", "autumn"]

EXAMPLE_QUESTIONS = [
    "How many baskets are there?",
    "What are the top 5 items?",
    "What goes with yogurt?",
    "Compare whole milk and soda",
    "Tell me about pastry",
    "Which month is the busiest?",
    "What are the shopping missions?",
    "What does lift mean?",
    "Forecast the next months",
    "Which items are rising?",
    "Which customers are at risk?",
]


class ChatAssistant:
    """Turns a question into an answer using BasketAnalytics, ItemGraph and GraphAlgorithms."""

    def __init__(self, analytics, repository, graph_getter, mission_settings=(10, 1.5, 3)):
        self.analytics = analytics
        self.repository = repository
        self.graph_getter = graph_getter      # a function: called when a graph is needed
        self.mission_settings = mission_settings
        self.forecaster = DemandForecaster(repository)
        self.segmenter = CustomerSegmenter(repository)
        self.churn = ChurnMonitor(repository)

    # ==================================================================
    # The one public method
    # ==================================================================
    def ask(self, question, last_item=None):
        """Answer one question.

        last_item is the item talked about in the previous answer, so that "what goes with it?"
        works. Returns a dictionary:
            answer       the reply, in plain sentences
            intent       which kind of question it was understood as
            table        optional {"columns": [...], "rows": [[...]]} to show under the reply
            source       which part of the system produced the numbers
            suggestions  follow-up questions the user can click
            item         the item this answer was about (hand it back as last_item next time)
        """
        question = str(question or "").strip()
        if question == "":
            return self._reply("Type a question, for example: " + EXAMPLE_QUESTIONS[0],
                               "empty", suggestions=EXAMPLE_QUESTIONS[:4])
        if len(question) > 300:
            return self._reply("That question is too long for me. Please keep it under 300 characters.",
                               "too_long", suggestions=EXAMPLE_QUESTIONS[:4])

        text = self._normalise(question)
        frequency = self.analytics.item_frequency()
        known = list(frequency["item"])
        items, notes, unknown, exact = self._find_items(text, known, frequency)

        # "it", "that one", "them" -> the item from the last answer
        if not items and last_item in known and re.search(r"\b(it|its|that|this one|that one)\b", text):
            items = [last_item]
        year = self._find_year(text)

        intent = self._decide(text, items, exact)
        handler = getattr(self, "_answer_" + intent)
        reply = handler(text, items, year, frequency)
        if notes:                       # tell the user about any guess we made
            reply["answer"] = " ".join(notes) + " " + reply["answer"]
        if intent in ("unknown",) and unknown:
            reply["answer"] = f"I could not find an item called '{unknown[0]}'. " + reply["answer"]
        return reply

    # ==================================================================
    # Step 1: reading the question
    # ==================================================================
    @staticmethod
    def _normalise(question):
        """Lower-case, and keep only letters, digits, spaces and '/' (as in rolls/buns)."""
        text = re.sub(r"[^a-z0-9/ ]+", " ", question.lower())
        return " " + re.sub(r"\s+", " ", text).strip() + " "

    @staticmethod
    def _singular(word):
        """'yogurts' -> 'yogurt', 'berries' -> 'berry'. Crude on purpose: it only has to be good enough."""
        if word.endswith("ies") and len(word) > 4:
            return word[:-3] + "y"
        if word.endswith("es") and len(word) > 4 and word[-3] in "sxz":
            return word[:-2]
        if word.endswith("s") and len(word) > 3 and not word.endswith("ss"):
            return word[:-1]
        return word

    def _find_items(self, text, known, frequency):
        """Find the items a question mentions.

        Pass 1: the full item name appears in the question (longest names first, so that
                'whole milk' is found before 'milk').
        Pass 2: a single word of an item name appears ('milk'). Several items may share the word,
                so we take the most popular and SAY that we guessed.
        Pass 3: nothing matched; look for a near-spelling ('yoghurt' -> 'yogurt').
        Returns (items found, notes about guesses, words that matched nothing, how many were named in full).
        """
        found, notes = [], []
        remaining = text

        for name in sorted(known, key=len, reverse=True):
            for form in (name, name + "s", name + "es"):
                pattern = " " + form + " "
                if pattern in remaining:
                    found.append((remaining.index(pattern), name))
                    remaining = remaining.replace(pattern, " ", 1)
                    break
        exact = len(found)                  # how many items were named in full (not guessed)

        popularity = dict(zip(frequency["item"], frequency["baskets"]))
        leftovers = [self._singular(w) for w in remaining.split()
                     if len(w) >= 4 and w not in STOP_WORDS]
        unmatched = []
        for word in leftovers:
            options = [name for name in known
                       if word in [self._singular(w) for w in re.split(r"[ /]", name)]]
            if options:
                best = max(options, key=lambda name: popularity[name])
                if best not in [name for _, name in found]:
                    found.append((text.find(word), best))
                    if len(options) > 1:
                        notes.append(f"I took '{word}' to mean {best} (the most popular of "
                                     f"{len(options)} items containing that word).")
            else:
                unmatched.append(word)

        if not found:                                  # pass 3: spelling mistakes
            words = [w for w in unmatched if w not in STOP_WORDS]
            vocabulary = set(known)
            for name in known:
                vocabulary.update(w for w in re.split(r"[ /]", name) if w not in STOP_WORDS)
            for word in words:
                if len(word) < 5:
                    continue
                close = difflib.get_close_matches(word, sorted(vocabulary), n=1, cutoff=0.85)
                if close:
                    name = close[0]
                    options = [n for n in known if name == n or name in re.split(r"[ /]", n)] or [name]
                    best = max(options, key=lambda n: popularity[n])
                    found.append((text.find(word), best))
                    notes.append(f"Did you mean '{name}'? I assumed so.")
                    break

        found.sort()
        names = []
        for _, name in found:
            if name not in names:
                names.append(name)
        unknown = [w for w in unmatched if w not in STOP_WORDS and not names]
        return names, notes, unknown, exact

    @staticmethod
    def _find_year(text):
        match = re.search(r"\b(2014|2015)\b", text)
        return match.group(1) if match else None

    def _topic(self, text):
        """The best-matching topic intent and its score. Longer phrases count for more than short ones."""
        best, best_score = "unknown", 0
        for intent, phrases in INTENT_WORDS.items():
            score = sum(len(phrase) for phrase in phrases if phrase in text)
            if score > best_score:
                best, best_score = intent, score
        return best, best_score

    def _decide(self, text, items, exact):
        """Work out what is being asked.

        An item named in FULL decides the question ('tell me about pastry'). An item we only
        GUESSED from one word does not: 'shopping missions' must not become 'shopping bags'.
        """
        topic, score = self._topic(text)
        if score > 0 and exact == 0:
            return topic

        def has(words):
            # short words must be whole words ('or' must not match inside 'for'); longer ones may
            # be part of a word ('recommend' also matches 'recommended')
            return any((w in text) if len(w) > 5 else (" " + w + " ") in text for w in words)

        if len(items) >= 2:
            if has(COMPARE_WORDS) and not has(["together", "same basket"]):
                return "compare"
            return "pair"
        if len(items) == 1:
            if has(["forecast", "predict", "next month", "expect"]):
                return "forecast"
            if has(TIME_WORDS):
                return "item_time"
            if has(PARTNER_WORDS):
                return "partners"
            return "item_profile"

        return topic

    # ==================================================================
    # Helpers for building replies
    # ==================================================================
    def _reply(self, answer, intent, table=None, source="", suggestions=None, item=None):
        return {"answer": answer, "intent": intent, "table": table, "source": source,
                "suggestions": suggestions or [], "item": item}

    @staticmethod
    def _range(year):
        return (f"{year}-01-01", f"{year}-12-31") if year else (None, None)

    @staticmethod
    def _when(year):
        return f" in {year}" if year else ""

    @staticmethod
    def _number(text):
        """The number in 'top 5 items' (default 5, between 1 and 20)."""
        match = re.search(r"\b(\d{1,2})\b", text)
        return min(max(int(match.group(1)), 1), 20) if match else 5

    @staticmethod
    def _percent(value):
        return f"{value:.1f}%"

    @staticmethod
    def _lift_words(lift):
        if lift >= 1.2:
            return "more often than chance would predict, so they are genuinely linked"
        if lift <= 0.9:
            return "LESS often than chance would predict (having one in the basket does not make the other more likely)"
        return "about as often as chance would predict"

    # ==================================================================
    # Step 3: one method per intent. Each is named _answer_<intent>.
    # ==================================================================
    def _answer_help(self, text, items, year, frequency):
        return self._reply(
            "I answer questions about this supermarket's data: popularity, what is bought together, "
            "busy months, basket sizes, members and shopping missions. I only use the database, so "
            "if I do not know something I will say so. Try one of these:",
            "help", source="No calculation, a list of examples", suggestions=EXAMPLE_QUESTIONS)

    def _answer_greeting(self, text, items, year, frequency):
        return self._reply("Hello! Ask me about the shop's baskets, for example which items sell best "
                           "or what goes with yogurt.", "greeting", suggestions=EXAMPLE_QUESTIONS[:4])

    def _answer_overview(self, text, items, year, frequency):
        start, end = self._range(year)
        o = self.analytics.overview(start, end)
        answer = (f"{'In ' + year + ', there' if year else 'There'} are {o['baskets']:,} baskets from "
                  f"{o['members']:,} members, covering {o['items']} different items, between "
                  f"{o['first_date']} and {o['last_date']}. A basket holds {o['avg_basket_size']} "
                  f"different items on average.")
        return self._reply(answer, "overview", source="BasketAnalytics.overview()",
                           suggestions=["What are the top 5 items?", "Which month is the busiest?",
                                        "How big is a basket?"])

    def _ranking(self, text, year, frequency, most):
        n = self._number(text)
        start, end = self._range(year)
        table = (self.analytics.top_items(n, start, end) if most
                 else self.analytics.least_items(n, start, end))
        rows = [[r["item"], int(r["baskets"]), self._percent(r["percent_of_baskets"])]
                for r in table.to_dict("records")]
        first = rows[0]
        word = "most" if most else "least"
        answer = (f"The {n} {word} popular items{self._when(year)}, by the number of baskets they appear in. "
                  f"{first[0].capitalize()} is {'first' if most else 'at the bottom'}, in {first[1]:,} "
                  f"{'basket' if first[1] == 1 else 'baskets'} ({first[2]} of all baskets).")
        return self._reply(answer, "top_items" if most else "least_items",
                           {"columns": ["Item", "Baskets", "Share"], "rows": rows},
                           "BasketAnalytics." + ("top_items()" if most else "least_items()"),
                           [f"What goes with {first[0]}?", f"Tell me about {first[0]}"], first[0])

    def _answer_top_items(self, text, items, year, frequency):
        return self._ranking(text, year, frequency, True)

    def _answer_least_items(self, text, items, year, frequency):
        return self._ranking(text, year, frequency, False)

    def _answer_top_pairs(self, text, items, year, frequency):
        n = self._number(text)
        start, end = self._range(year)
        table = self.analytics.top_pairs(n, 1, start, end)
        rows = [[f"{r['item_a']} + {r['item_b']}", int(r["together"]), r["lift"]]
                for r in table.to_dict("records")]
        top = table.iloc[0]
        answer = (f"The pair bought together most often{self._when(year)} is {top['item_a']} and "
                  f"{top['item_b']}, in {int(top['together'])} baskets. Its lift is {top['lift']}, so they "
                  f"are bought together {self._lift_words(top['lift'])}. Frequent pairs are mostly just "
                  f"popular items meeting by chance, which is why lift matters.")
        return self._reply(answer, "top_pairs",
                           {"columns": ["Pair", "Baskets together", "Lift"], "rows": rows},
                           "BasketAnalytics.top_pairs()",
                           ["What does lift mean?", "What are the shopping missions?"])

    def _answer_missions(self, text, items, year, frequency):
        together, lift, size = self.mission_settings
        missions = GraphAlgorithms(self.graph_getter()).shopping_missions(together, lift, size)
        if not missions:
            return self._reply("With the current settings no group of items is linked strongly enough "
                               "to count as a mission.", "missions", source="GraphAlgorithms.shopping_missions()")
        rows = [[", ".join(m["items"]), m["size"], m["average_lift"]] for m in missions[:6]]
        answer = (f"I found {len(missions)} shopping missions: groups of at least {size} items that are linked "
                  f"by strong ties (bought together at least {together} times with lift of at least {lift}). "
                  f"The biggest has {missions[0]['size']} items. They are found with a breadth-first "
                  f"search over the item graph.")
        return self._reply(answer, "missions",
                           {"columns": ["Items in the mission", "Size", "Average lift"], "rows": rows},
                           "GraphAlgorithms.shopping_missions() (breadth-first search)",
                           ["What does lift mean?", "Show the top pairs"], missions[0]["items"][0])

    def _answer_categories(self, text, items, year, frequency):
        start, end = self._range(year)
        table = self.analytics.category_frequency(start, end)
        rows = [[r["category"], int(r["purchases"]), self._percent(r["percent_of_purchases"])]
                for r in table.to_dict("records")]
        first = rows[0]
        answer = (f"{first[0].capitalize()} is the biggest category{self._when(year)}, with {first[1]:,} "
                  f"purchases ({first[2]} of everything bought). There are {len(rows)} categories in total.")
        return self._reply(answer, "categories",
                           {"columns": ["Category", "Purchases", "Share"], "rows": rows[:8]},
                           "BasketAnalytics.category_frequency()",
                           ["What are the top 5 items?", "What are the shopping missions?"])

    def _answer_busiest(self, text, items, year, frequency):
        start, end = self._range(year)
        quiet = any(w in text for w in ("quiet", "slowest", "worst"))
        if "day" in text.replace("today", ""):
            table = self.analytics.daily_activity(start, end)
            label, column = "day", "day"
        else:
            table = self.analytics.monthly_activity(start, end)
            label, column = "month", "month"
        if table.empty:
            return self._reply("There is no data for that period.", "busiest")
        ordered = table.sort_values("baskets", ascending=quiet)
        rows = [[r[column], int(r["baskets"])] for r in ordered.head(5).to_dict("records")]
        word = "quietest" if quiet else "busiest"
        answer = (f"The {word} {label}{self._when(year)} was {rows[0][0]}, with {rows[0][1]:,} baskets. "
                  f"Here are the five {word} {label}s.")
        return self._reply(answer, "busiest",
                           {"columns": [label.capitalize(), "Baskets"], "rows": rows},
                           "BasketAnalytics.monthly_activity()" if label == "month"
                           else "BasketAnalytics.daily_activity()",
                           ["How many baskets are there?", "What are the top 5 items?"])

    def _answer_basket_size(self, text, items, year, frequency):
        start, end = self._range(year)
        stats = self.analytics.basket_size_stats(start, end)
        answer = (f"A typical basket{self._when(year)} holds {stats['median']:g} different items (the median); "
                  f"the average is {stats['mean']}. The most common size is {stats['most_common']}, "
                  f"the smallest is {stats['smallest']} and the largest is {stats['largest']}. "
                  f"These are small baskets, which is why strong item pairs are rare.")
        return self._reply(answer, "basket_size", source="BasketAnalytics.basket_size_stats()",
                           suggestions=["How many baskets are there?", "Show the top pairs"])

    def _answer_members(self, text, items, year, frequency):
        start, end = self._range(year)
        table = self.analytics.top_members(self._number(text), start, end)
        rows = [[int(r["member"]), int(r["baskets"]), int(r["different_items"])]
                for r in table.to_dict("records")]
        answer = (f"The most active member{self._when(year)} is member {rows[0][0]}, with {rows[0][1]} "
                  f"baskets and {rows[0][2]} different items. Members are identified only by number.")
        return self._reply(answer, "members",
                           {"columns": ["Member", "Baskets", "Different items"], "rows": rows},
                           "BasketAnalytics.top_members()",
                           ["Do customers come back?", "How many baskets are there?"])

    def _answer_repeat(self, text, items, year, frequency):
        start, end = self._range(year)
        s = self.analytics.repeat_customer_summary(start, end)
        top = self.analytics.repeat_items(5, 30, start, end)
        rows = [[r["item"], int(r["buyers"]), f"{r['repeat_rate']}%"] for r in top.to_dict("records")]
        answer = (f"{s['repeat_rate_percent']}% of members shopped more than once{self._when(year)} "
                  f"({s['repeat_members']:,} of {s['members']:,}). The average gap between visits is "
                  f"{s['avg_days_between_visits']} days.")
        return self._reply(answer, "repeat",
                           {"columns": ["Item", "Buyers", "Rebought by"], "rows": rows},
                           "BasketAnalytics.repeat_customer_summary() and repeat_items()",
                           ["Who are the top members?"])

    def _answer_lift_meaning(self, text, items, year, frequency):
        answer = ("Support is the share of all baskets that contain both items. Confidence is, of the baskets "
                  "with item A, the share that also contain B. Lift compares how often two items are bought "
                  "together with how often chance alone would put them together: 1 means exactly chance, "
                  "above 1 means linked, below 1 means they appear together LESS than chance. "
                  "In this data most pairs have a lift below 1.")
        return self._reply(answer, "lift_meaning", source="Definitions used by ItemGraph",
                           suggestions=["What are the top pairs?", "What goes with yogurt?"])

    def _answer_forecast(self, text, items, year, frequency):
        item = items[0] if items else None
        if item is None and any(w in text for w in ("rising", "falling", "growing", "declining", "increasing",
                                                    "decreasing", "trending", "movers", "stock up")):
            return self._answer_movers()
        f = self.forecaster.forecast(item, 3)
        label = item or "the whole shop"
        rows = [[r["month"], round(r["forecast"]), f"{round(r['low'])} to {round(r['high'])}"] for r in f["forecast"]]
        trend = f["trend"]
        answer = (f"For {label}, I expect about {rows[0][1]} baskets in {rows[0][0]} (likely {rows[0][2]}). "
                  f"I used '{f['method']}', whichever of five time-series and regression methods predicted the "
                  f"last 6 months best. ")
        if trend["slope"] is not None and trend["slope_t"] is not None:
            direction = "rising" if trend["slope"] > 0 else "falling"
            if trend["slope_significant"]:
                answer += (f"The fitted straight line is {direction} by about {abs(trend['slope']):.1f} baskets per month "
                           f"(t = {trend['slope_t']}, R-squared {trend['r2']}), which is statistically significant. ")
            else:
                answer += (f"The fitted straight line changes by only {trend['slope']:.1f} baskets per month "
                           f"(t = {trend['slope_t']}), which is not significant, so there is no clear trend. ")
        answer += ("It beat 'same as last month'." if f["beats_baseline"] else
                   "None of the methods beat 'same as last month', so treat this as 'about the same as now'.")
        return self._reply(answer, "forecast", {"columns": ["Month", "Forecast", "Likely range"], "rows": rows},
                           "DemandForecaster.forecast(): linear regression and time series, with a backtest",
                           ["Which items are rising?", "Which month is the busiest?"], item)

    def _answer_movers(self):
        result = self.forecaster.forecast_items(8)
        rows = [[r["item"], r["status"], r["slope"], r["t"], round(r["forecast"])] for r in result["movers"]]
        answer = (f"Of {result['tested']} items tested, {result['rising']} have a significantly rising monthly trend "
                  f"and {result['falling']} a falling one (|t| above 2). Roughly {result['expected_by_chance']} would "
                  f"look like movers by chance alone, so the biggest movers below are the ones to trust.")
        return self._reply(answer, "forecast", {"columns": ["Item", "Trend", "Slope per month", "t", f"{result['month']}"],
                                                "rows": rows},
                           "DemandForecaster.forecast_items(): one linear regression per item",
                           ["Forecast the next months"])

    def _answer_segments(self, text, items, year, frequency):
        result = self.segmenter.segment(4)
        rows = [[s["name"], s["size"], f"{s['share']}%", s["baskets"], s["recency_days"]] for s in result["segments"]]
        answer = (f"I grouped {result['members']:,} members into {result['k']} segments with k-means clustering, using days since the "
                  f"last visit, number of baskets and average basket size. The biggest is '{rows[0][0]}' with {rows[0][1]:,} members.")
        return self._reply(answer, "segments", {"columns": ["Segment", "Members", "Share", "Baskets", "Days since last visit"], "rows": rows},
                           "CustomerSegmenter.segment() (k-means)", ["Which customers are at risk?", "Do customers come back?"])

    def _answer_churn(self, text, items, year, frequency):
        now = self.churn.assess()
        check = self.churn.evaluate()
        answer = (f"Comparing each member with their own visiting rhythm, {now['counts']['At risk']} members are at risk, "
                  f"{now['counts']['Slipping']} are slipping and {now['counts']['Active']} are active. But a backtest says: {check['verdict']}")
        rows = [[r["member"], r["days_away"], r["typical_gap_days"]] for r in now["rows"][:5]]
        return self._reply(answer, "churn", {"columns": ["Member", "Days away", "Usual gap (days)"], "rows": rows},
                           "ChurnMonitor.assess() and evaluate()", ["How are customers grouped?", "Do customers come back?"])

    # ---------------- questions about named items ----------------
    def _answer_item_profile(self, text, items, year, frequency):
        name = items[0]
        start, end = self._range(year)
        freq = self.analytics.item_frequency(start, end)
        rows_all = freq.to_dict("records")
        row = next((r for r in rows_all if r["item"] == name), None)
        if row is None:
            return self._reply(f"{name.capitalize()} was not bought{self._when(year)}.", "item_profile", item=name)
        rank = 1 + sum(1 for r in rows_all if r["baskets"] > row["baskets"])
        partners = GraphAlgorithms(self.graph_getter()).recommend(name, 3, "lift", 10)
        answer = (f"{name.capitalize()} ({row['category']}) appears in {int(row['baskets']):,} baskets"
                  f"{self._when(year)}, which is {self._percent(row['percent_of_baskets'])} of them. "
                  f"That ranks {rank} of {len(rows_all)} items.")
        if partners:
            answer += (f" Its strongest partner by lift is {partners[0]['item']} "
                       f"(lift {partners[0]['lift']:.2f}, together in {partners[0]['together']} baskets).")
        table = {"columns": ["Partner", "Together", "Lift"],
                 "rows": [[p["item"], p["together"], round(p["lift"], 2)] for p in partners]} if partners else None
        return self._reply(answer, "item_profile", table,
                           "BasketAnalytics.item_frequency() and GraphAlgorithms.recommend()",
                           [f"What goes with {name}?", f"When is {name} bought most?"], name)

    def _answer_partners(self, text, items, year, frequency):
        name = items[0]
        n = self._number(text) if re.search(r"\b\d\b", text) and "top" in text else 5
        algorithms = GraphAlgorithms(self.graph_getter())
        by = "together" if any(w in text for w in ("often", "most", "frequent", "commonly")) else "lift"
        direct = algorithms.recommend(name, n, by, 10)
        if not direct:
            return self._reply(f"No item has been bought with {name} often enough (at least 10 baskets) "
                               f"to make a reliable recommendation.", "partners", item=name,
                               source="GraphAlgorithms.recommend()")
        rows = [[p["item"], p["together"], f"{p['confidence'] * 100:.1f}%", round(p["lift"], 2)] for p in direct]
        top = direct[0]
        order = "bought with it most often" if by == "together" else "most strongly linked to it (highest lift)"
        answer = (f"The item {order} is {top['item']}: together in {top['together']} baskets, and "
                  f"{top['confidence'] * 100:.1f}% of {name} baskets also contain it. Its lift is "
                  f"{top['lift']:.2f}, meaning they are bought together {self._lift_words(top['lift'])}.")
        return self._reply(answer, "partners",
                           {"columns": ["Item", "Together", "Of its baskets", "Lift"], "rows": rows},
                           f"GraphAlgorithms.recommend(by='{by}'), a heap-based top-k",
                           [f"Tell me about {name}", f"When is {name} bought most?"], name)

    def _answer_pair(self, text, items, year, frequency):
        a, b = items[0], items[1]
        graph = self.graph_getter()
        together = graph.weight(a, b)
        if together == 0:
            return self._reply(f"{a.capitalize()} and {b} have never been bought in the same basket.",
                               "pair", source="ItemGraph.weight()", item=a)
        lift = graph.lift(a, b)
        answer = (f"{a.capitalize()} and {b} were bought together in {together} baskets. "
                  f"{graph.confidence(a, b) * 100:.1f}% of {a} baskets also hold {b}, and "
                  f"{graph.confidence(b, a) * 100:.1f}% of {b} baskets also hold {a}. Their lift is "
                  f"{lift:.2f}: they are bought together {self._lift_words(lift)}.")
        return self._reply(answer, "pair", source="ItemGraph.weight(), confidence() and lift()",
                           suggestions=[f"What goes with {a}?", f"What goes with {b}?"], item=a)

    def _answer_compare(self, text, items, year, frequency):
        start, end = self._range(year)
        freq = self.analytics.item_frequency(start, end)
        records = {r["item"]: r for r in freq.to_dict("records")}
        order = list(freq["item"])
        rows = []
        for name in items[:3]:
            if name not in records:
                rows.append([name, 0, "0.0%", "-"])
                continue
            r = records[name]
            rows.append([name, int(r["baskets"]), self._percent(r["percent_of_baskets"]), order.index(name) + 1])
        ranked = sorted((r for r in rows if r[1] > 0), key=lambda r: -r[1])
        answer = (f"{ranked[0][0].capitalize()} is the more popular{self._when(year)}, in {ranked[0][1]:,} baskets "
                  f"({ranked[0][2]}). ") if ranked else ""
        if len(ranked) > 1:
            answer += f"{ranked[1][0].capitalize()} appears in {ranked[1][1]:,} ({ranked[1][2]})."
        return self._reply(answer.strip() or "No sales found for those items.", "compare",
                           {"columns": ["Item", "Baskets", "Share", "Rank"], "rows": rows},
                           "BasketAnalytics.item_frequency()",
                           [f"Are {items[0]} and {items[1]} bought together?"], items[0])

    def _answer_item_time(self, text, items, year, frequency):
        name = items[0]
        counts = {}
        for basket in self.repository.search_baskets(item_name=name):
            month = basket["purchase_date"][:7]
            if year and not month.startswith(year):
                continue
            counts[month] = counts.get(month, 0) + 1
        if not counts:
            return self._reply(f"I found no purchases of {name}{self._when(year)}.", "item_time", item=name)
        ordered = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
        rows = [[m, c] for m, c in ordered[:5]]
        answer = (f"{name.capitalize()} sold best in {rows[0][0]}, in {rows[0][1]} baskets"
                  f"{self._when(year)}. The weakest month was {min(counts, key=lambda m: (counts[m], m))} "
                  f"with {min(counts.values())}.")
        return self._reply(answer, "item_time", {"columns": ["Month", "Baskets"], "rows": rows},
                           "BasketRepository.search_baskets(), counted by month",
                           [f"Tell me about {name}", f"What goes with {name}?"], name)

    def _answer_unknown(self, text, items, year, frequency):
        return self._reply(
            "I did not understand that. I can answer questions about item popularity, what is bought together, "
            "busy periods, basket sizes, members and shopping missions. Name an item (for example 'yogurt') "
            "or try one of these:", "unknown", source="No answer was guessed", suggestions=EXAMPLE_QUESTIONS[:5])
