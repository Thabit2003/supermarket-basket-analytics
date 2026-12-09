"""
category_mapper.py

Groups the individual items into broader categories.

The dataset has no category column, so these groups are our own choice,
made by hand. This is a judgement call, and the report should say so.
The mapper only does one job: given an item name, tell us its category.
"""


class CategoryMapper:
    """Looks up the category of an item, e.g. 'whole milk' -> 'dairy and eggs'."""

    # Category name -> the items that belong to it. The item names here are
    # the CLEANED names (lower case, bags/liqueur already merged).
    CATEGORIES = {
        "dairy and eggs": [
            "whole milk", "butter milk", "uht-milk", "condensed milk", "butter",
            "margarine", "cream", "whipped/sour cream", "yogurt", "curd",
            "domestic eggs",
        ],
        "cheese": [
            "cream cheese", "curd cheese", "hard cheese", "processed cheese",
            "sliced cheese", "soft cheese", "specialty cheese", "spread cheese",
        ],
        "fruit and vegetables": [
            "tropical fruit", "citrus fruit", "pip fruit", "berries", "grapes",
            "other vegetables", "root vegetables", "onions", "herbs",
            "specialty vegetables", "packaged fruit/vegetables",
        ],
        "bakery": [
            "brown bread", "white bread", "semi-finished bread", "rolls/buns",
            "roll products", "pastry", "long life bakery product", "zwieback",
            "waffles", "cake bar",
        ],
        "meat and fish": [
            "beef", "chicken", "pork", "turkey", "ham", "hamburger meat", "meat",
            "sausage", "frankfurter", "organic sausage", "liver loaf",
            "meat spreads", "fish",
        ],
        "frozen food": [
            "ice cream", "frozen dessert", "frozen fruits", "frozen meals",
            "frozen potato products", "frozen vegetables", "frozen fish",
            "frozen chicken",
        ],
        "tinned and jarred food": [
            "canned fish", "canned fruit", "canned vegetables",
            "pickled vegetables", "ready soups", "soups",
        ],
        "pantry and cooking": [
            "flour", "sugar", "salt", "rice", "pasta", "oil", "vinegar",
            "spices", "baking powder", "cereals", "ketchup", "mayonnaise",
            "mustard", "sauces", "salad dressing", "specialty fat",
            "artif. sweetener", "instant food products", "potato products",
            "finished products", "preservation products",
        ],
        "snacks and sweets": [
            "candy", "chocolate", "chewing gum", "chocolate marshmallow",
            "cooking chocolate", "specialty chocolate", "specialty bar",
            "nut snack", "nuts/prunes", "popcorn", "salty snack",
            "snack products", "tidbits", "dessert", "pudding powder",
            "sweet spreads", "jam", "honey", "syrup",
        ],
        "soft drinks, coffee and tea": [
            "bottled water", "soda", "fruit/vegetable juice", "beverages",
            "misc. beverages", "coffee", "instant coffee", "tea", "cocoa drinks",
        ],
        "alcohol": [
            "bottled beer", "canned beer", "brandy", "liquor",
            "liquor (appetizer)", "prosecco", "red/blush wine", "rum",
            "sparkling wine", "whisky", "white wine",
        ],
        "household and cleaning": [
            "abrasive cleaner", "bathroom cleaner", "cleaner", "decalcifier",
            "detergent", "dish cleaner", "softener", "toilet cleaner",
            "kitchen towels", "napkins", "cling film/bags", "shopping bags",
            "candles", "light bulbs", "dishes", "cookware", "kitchen utensil",
            "house keeping products",
        ],
        "health and beauty": [
            "baby cosmetics", "dental care", "female sanitary products",
            "hair spray", "hygiene articles", "make up remover",
            "male cosmetics", "skin care", "soap", "rubbing alcohol",
        ],
        "pets and garden": [
            "cat food", "dog food", "pet care", "pot plants", "flower (seeds)",
            "flower soil/fertilizer",
        ],
        "other": [
            "newspapers", "photo/film", "seasonal products", "organic products",
        ],
    }

    # Used for any item name we have not listed above.
    UNKNOWN = "other"

    def __init__(self):
        # Flip the dictionary around so a lookup is one step:
        # item name -> category name.
        self.item_to_category = {}
        for category, items in self.CATEGORIES.items():
            for item in items:
                self.item_to_category[item] = category

    def get_category(self, item_name):
        """Return the category of an item (or 'other' if we do not know it)."""
        return self.item_to_category.get(item_name, self.UNKNOWN)

    def category_names(self):
        """Return the list of all category names."""
        return list(self.CATEGORIES.keys())

    def unmapped_items(self, item_names):
        """Return the items from item_names that are not in any category."""
        missing = []
        for name in item_names:
            if name not in self.item_to_category:
                missing.append(name)
        return missing
