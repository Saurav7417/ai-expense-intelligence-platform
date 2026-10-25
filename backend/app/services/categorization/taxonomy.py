"""The fixed category set. The LLM may only answer with one of these slugs."""
from enum import Enum


class CategorySlug(str, Enum):
    groceries = "groceries"
    dining = "dining"
    transport = "transport"
    housing = "housing"
    utilities = "utilities"
    health = "health"
    entertainment = "entertainment"
    shopping = "shopping"
    travel = "travel"
    education = "education"
    subscriptions = "subscriptions"
    other = "other"


CATEGORY_NAMES = {
    "groceries": "Groceries", "dining": "Dining & food delivery", "transport": "Transport",
    "housing": "Housing & rent", "utilities": "Utilities & bills", "health": "Health",
    "entertainment": "Entertainment", "shopping": "Shopping", "travel": "Travel",
    "education": "Education", "subscriptions": "Subscriptions", "other": "Other",
}

CATEGORY_HINTS = {
    "groceries": "supermarkets, grocery stores, fresh produce, quick-commerce groceries",
    "dining": "restaurants, cafes, bars, food delivery, takeaway",
    "transport": "fuel, ride-hailing, taxis, metro, parking, tolls, vehicle servicing",
    "housing": "rent, home maintenance, furniture repair, society fees",
    "utilities": "electricity, water, gas, internet, mobile recharge, DTH",
    "health": "doctors, pharmacy, diagnostics, gym, insurance premiums",
    "entertainment": "movies, concerts, games, events, hobbies",
    "shopping": "clothes, electronics, household goods, online marketplaces",
    "travel": "flights, trains, hotels, holiday bookings, visas",
    "education": "tuition, courses, books, exam fees",
    "subscriptions": "recurring digital services: streaming, music, cloud storage, software",
    "other": "anything that does not clearly fit above",
}
