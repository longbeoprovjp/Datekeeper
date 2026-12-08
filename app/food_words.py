"""The foods the photo recogniser chooses between (plus every food name you've added before), with their type.
Add to this list freely: each entry is (name shown and saved, type, extra words that help the model, or "")."""

FOODS = [
    # fruit
    ("Apples", "Produce", "red apples"), ("Green apples", "Produce", ""), ("Bananas", "Produce", ""),
    ("Oranges", "Produce", ""), ("Mandarins", "Produce", "small mandarin oranges, clementines"),
    ("Lemons", "Produce", ""), ("Limes", "Produce", ""), ("Grapefruit", "Produce", ""),
    ("Grapes", "Produce", "a bunch of grapes"), ("Strawberries", "Produce", ""), ("Blueberries", "Produce", ""),
    ("Raspberries", "Produce", ""), ("Blackberries", "Produce", ""), ("Cherries", "Produce", ""),
    ("Pears", "Produce", ""), ("Peaches", "Produce", ""), ("Plums", "Produce", ""), ("Apricots", "Produce", ""),
    ("Nectarines", "Produce", ""), ("Kiwis", "Produce", "kiwi fruit"), ("Mango", "Produce", ""),
    ("Pineapple", "Produce", ""), ("Watermelon", "Produce", ""), ("Cantaloupe", "Produce", "cantaloupe melon"),
    ("Honeydew melon", "Produce", ""), ("Papaya", "Produce", ""), ("Avocados", "Produce", ""),
    ("Pomegranate", "Produce", ""), ("Coconut", "Produce", ""), ("Dragon fruit", "Produce", "pitaya"),
    ("Lychees", "Produce", ""), ("Longan", "Produce", "longan fruit"), ("Rambutan", "Produce", ""),
    ("Durian", "Produce", ""), ("Jackfruit", "Produce", ""), ("Guava", "Produce", ""),
    ("Passion fruit", "Produce", ""), ("Persimmons", "Produce", ""), ("Figs", "Produce", ""),
    ("Dates", "Produce", "dried date fruit"), ("Starfruit", "Produce", "carambola"),
    # vegetables
    ("Tomatoes", "Produce", ""), ("Cherry tomatoes", "Produce", ""), ("Potatoes", "Produce", ""),
    ("Sweet potatoes", "Produce", ""), ("Onions", "Produce", ""), ("Red onions", "Produce", ""),
    ("Green onions", "Produce", "scallions, spring onions"), ("Shallots", "Produce", ""), ("Garlic", "Produce", ""),
    ("Ginger", "Produce", "ginger root"), ("Carrots", "Produce", ""), ("Celery", "Produce", ""),
    ("Cucumbers", "Produce", ""), ("Zucchini", "Produce", ""), ("Eggplant", "Produce", "aubergine"),
    ("Bell peppers", "Produce", ""), ("Chili peppers", "Produce", "hot chilies"), ("Jalapeños", "Produce", ""),
    ("Broccoli", "Produce", ""), ("Cauliflower", "Produce", ""), ("Cabbage", "Produce", ""),
    ("Napa cabbage", "Produce", "chinese cabbage"), ("Bok choy", "Produce", ""), ("Lettuce", "Produce", ""),
    ("Romaine lettuce", "Produce", ""), ("Spinach", "Produce", ""), ("Kale", "Produce", ""),
    ("Mixed salad greens", "Produce", "bag of salad leaves"), ("Asparagus", "Produce", ""),
    ("Green beans", "Produce", ""), ("Snow peas", "Produce", ""), ("Corn", "Produce", "corn on the cob"),
    ("Mushrooms", "Produce", ""), ("Enoki mushrooms", "Produce", ""), ("Shiitake mushrooms", "Produce", ""),
    ("Bean sprouts", "Produce", ""), ("Pumpkin", "Produce", ""), ("Butternut squash", "Produce", ""),
    ("Radishes", "Produce", ""), ("Daikon", "Produce", "white radish"), ("Beets", "Produce", "beetroot"),
    ("Leeks", "Produce", ""), ("Okra", "Produce", ""), ("Bitter melon", "Produce", ""),
    ("Taro", "Produce", ""), ("Lemongrass", "Produce", ""),
    # herbs
    ("Cilantro", "Produce", "fresh coriander leaves"), ("Basil", "Produce", "fresh basil"),
    ("Thai basil", "Produce", ""), ("Mint", "Produce", "fresh mint leaves"), ("Parsley", "Produce", ""),
    ("Dill", "Produce", ""), ("Perilla leaves", "Produce", "tia to, shiso"),
    # bakery
    ("Bread", "Bakery", "a loaf of bread"), ("Sliced bread", "Bakery", "bag of sliced sandwich bread"),
    ("Baguette", "Bakery", ""), ("Bagels", "Bakery", ""), ("Croissants", "Bakery", ""), ("Muffins", "Bakery", ""),
    ("Tortillas", "Bakery", "flour tortillas"), ("Buns", "Bakery", "bread rolls"), ("Cake", "Bakery", ""),
    ("Donuts", "Bakery", ""), ("Cookies", "Bakery", ""),
    # dairy & eggs
    ("Eggs", "Dairy", "a carton of eggs"), ("Milk", "Dairy", "a jug of milk"), ("Butter", "Dairy", ""),
    ("Cheese", "Dairy", "a block of cheese"), ("Sliced cheese", "Dairy", ""), ("Yogurt", "Dairy", ""),
    ("Cream", "Dairy", "heavy cream"), ("Sour cream", "Dairy", ""), ("Cream cheese", "Dairy", ""),
    ("Tofu", "Dairy", "a block of tofu"),
    # meat & fish
    ("Chicken", "Meat & fish", "raw chicken"), ("Chicken breast", "Meat & fish", "raw chicken breasts"),
    ("Chicken thighs", "Meat & fish", ""), ("Chicken wings", "Meat & fish", ""), ("Beef", "Meat & fish", "raw beef"),
    ("Ground beef", "Meat & fish", "minced beef"), ("Steak", "Meat & fish", "raw steak"),
    ("Pork", "Meat & fish", "raw pork"), ("Pork belly", "Meat & fish", ""), ("Ground pork", "Meat & fish", ""),
    ("Bacon", "Meat & fish", ""), ("Sausages", "Meat & fish", ""), ("Ham", "Meat & fish", ""),
    ("Fish", "Meat & fish", "a whole raw fish"), ("Salmon", "Meat & fish", "raw salmon fillet"),
    ("Shrimp", "Meat & fish", "prawns"), ("Squid", "Meat & fish", ""), ("Crab", "Meat & fish", ""),
    ("Clams", "Meat & fish", "shellfish"), ("Lamb", "Meat & fish", ""),
    # leftovers & cooked food
    ("Leftover rice", "Leftovers", "cooked rice in a container"), ("Leftover soup", "Leftovers", "soup in a container"),
    ("Leftover noodles", "Leftovers", ""), ("Leftover pasta", "Leftovers", ""), ("Leftover pizza", "Leftovers", "pizza slices"),
    ("Leftover curry", "Leftovers", ""), ("Leftover stew", "Leftovers", ""), ("Pho", "Leftovers", "vietnamese noodle soup"),
    ("Fried rice", "Leftovers", ""), ("Stir fry", "Leftovers", "stir-fried vegetables and meat"),
    ("Roast chicken", "Leftovers", "cooked whole chicken"), ("Sandwich", "Leftovers", ""), ("Salad", "Leftovers", "prepared salad"),
    ("Dumplings", "Leftovers", ""), ("Spring rolls", "Leftovers", ""), ("Sushi", "Leftovers", ""),
    # other
    ("Rice", "Pantry", "uncooked rice in a bag"), ("Noodles", "Pantry", "dried noodles"), ("Pasta", "Pantry", "dry pasta"),
    ("Juice", "Drinks", "a bottle of juice"), ("Orange juice", "Drinks", ""), ("Soda", "Drinks", "soda cans"),
    ("Ice cream", "Frozen", ""), ("Frozen vegetables", "Frozen", "bag of frozen vegetables"),
]

TEMPLATES = ["a photo of {}.", "a photo of {}, a type of food.", "a close-up photo of {}.", "{} in a kitchen."]
