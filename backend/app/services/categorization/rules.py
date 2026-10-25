"""Deterministic keyword baseline. Also the fallback when the LLM is unavailable or invalid.

Scoring: sum of matched keyword lengths per category (longer phrases are more specific).
No match -> None, so the caller can mark the row as needing review.
"""
import re

KEYWORDS: dict[str, list[str]] = {
    "groceries": ["bigbasket", "blinkit", "zepto", "grofers", "dmart", "d mart", "reliance fresh",
                  "more supermarket", "spencer", "walmart", "kroger", "costco", "trader joe",
                  "whole foods", "supermarket", "grocery", "groceries", "vegetables", "fruits",
                  "kirana", "instamart", "milk", "dairy", "bakery"],
    "dining": ["swiggy", "zomato", "dominos", "domino", "pizza", "mcdonald", "kfc", "burger",
               "starbucks", "cafe", "coffee", "restaurant", "dhaba", "biryani", "bar &", "pub",
               "eatery", "diner", "bistro", "food court", "dinner", "lunch", "breakfast",
               "takeaway", "haldiram", "subway", "chaayos"],
    "transport": ["uber", "ola cabs", "ola ", "rapido", "metro", "petrol", "diesel", "fuel",
                  "indian oil", "hp petrol", "bharat petroleum", "shell", "parking", "fastag",
                  "toll", "cab", "taxi", "auto rickshaw", "bus pass", "car service", "lyft"],
    "housing": ["rent", "landlord", "maintenance charge", "society maintenance", "plumber",
                "electrician", "carpenter", "house help", "property tax", "mortgage"],
    "utilities": ["electricity", "bijli", "water bill", "gas bill", "piped gas", "broadband",
                  "wifi", "internet bill", "jio", "airtel", "vodafone", "bsnl", "recharge",
                  "dth", "tata play", "postpaid", "prepaid", "utility"],
    "health": ["pharmacy", "apollo", "medplus", "1mg", "netmeds", "hospital", "clinic", "doctor",
               "dentist", "diagnostic", "pathology", "lab test", "gym", "cult.fit", "cultfit",
               "yoga", "insurance premium", "health insurance", "medicine", "physio", "optical"],
    "entertainment": ["pvr", "inox", "cinema", "movie", "bookmyshow", "concert", "playstation",
                      "steam games", "xbox", "bowling", "arcade", "amusement", "theme park",
                      "museum", "comedy show", "gaming"],
    "shopping": ["amazon", "flipkart", "myntra", "ajio", "nykaa", "meesho", "ikea", "zara",
                 "h&m", "decathlon", "croma", "reliance digital", "apple store", "mall",
                 "clothing", "shoes", "electronics", "furniture", "lifestyle store", "westside"],
    "travel": ["irctc", "makemytrip", "goibibo", "cleartrip", "airline", "indigo", "air india",
               "vistara", "spicejet", "airbnb", "booking.com", "oyo", "hotel", "resort", "hostel",
               "visa fee", "flight", "train ticket", "railway", "expedia"],
    "education": ["udemy", "coursera", "byju", "unacademy", "tuition", "school fee", "college fee",
                  "exam fee", "textbook", "stationery", "library", "course fee", "coaching"],
    "subscriptions": ["netflix", "spotify", "hotstar", "prime video", "youtube premium", "disney",
                      "icloud", "google one", "dropbox", "chatgpt", "openai", "notion", "github",
                      "adobe", "microsoft 365", "audible", "subscription", "membership renewal"],
}

_COMPILED = {
    cat: [(kw, re.compile(r"(?<![a-z0-9])" + re.escape(kw.strip()) + r"(?![a-z])"))
          for kw in kws]
    for cat, kws in KEYWORDS.items()
}


def rule_categorize(merchant: str, description: str = "") -> str | None:
    text = f" {merchant} {description} ".lower()
    best_cat, best_score = None, 0
    for cat, patterns in _COMPILED.items():
        score = sum(len(kw.strip()) for kw, rx in patterns if rx.search(text))
        if score > best_score:
            best_cat, best_score = cat, score
    return best_cat
