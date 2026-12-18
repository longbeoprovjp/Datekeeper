# Phone scanning

[← Back to README](../README.md) · [Setup steps](setup.md#phone-scanning)

The scan page (`/scan`) adds groceries in three ways: by barcode, by reading the expiry date off a photo, and by
recognising food that has no barcode. All three fill in the same form, which you check before saving.

- [Barcodes](#barcodes)
- [Expiry dates from a photo](#expiry-dates-from-a-photo)
- [Food without a barcode](#food-without-a-barcode)
- [Privacy](#privacy)
- [Accuracy and limits](#accuracy-and-limits)

## Barcodes

There are three ways to enter a barcode:
- **Phone camera:** via [html5-qrcode](https://github.com/mebjas/html5-qrcode), which also works on iPhones.
- **Typing it in.**
- **A USB or Bluetooth barcode scanner** on a computer. These "type" the digits and press Enter.

Each barcode is looked up in this order:

1. **Your own table first.** If you've added this barcode before, the name and type you gave it win. This also
   works offline.
2. **Then [Open Food Facts](https://world.openfoodfacts.org/)**, a free, open product database. Only the
   barcode number is sent. Its category tags are mapped to the app's types (Dairy, Drinks, Frozen, ...).
   Answers are cached for 30 days, and unknown barcodes are re-checked after a day.
3. **Unknown barcode?** Type the name once. From then on, that barcode means that name.

The form fills in how long the item lasts and where it's kept from the last time you added the same food (or,
failing that, the same type). It also shows how many of that item you already have.

Code: [`barcode_lookup` in app/scanning.py](../app/scanning.py), tests in [tests/test_barcode.py](../tests/test_barcode.py).

## Expiry dates from a photo

Tap **Read the date from a photo** and take a close-up of the printed date.

1. **Reading the text.** The photo goes to the server, where [RapidOCR](https://github.com/RapidAI/RapidOCR)
   reads the text on it ([app/ocr.py](../app/ocr.py)).
2. **Finding the date.** [app/dates.py](../app/dates.py) picks out the dates and ranks them:
   - Dates next to **BEST BEFORE, USE BY, EXP, BB, BBE, HSD** and similar labels rank first.
   - Dates next to **MFG, PACKED, PROD, NSX** are marked "made on" and rank last.
   - French, Spanish and German labels and month names work too: `À CONSOMMER AVANT 1 AOÛT 2027`,
     `CAD 03 ENE 2028`, `MHD 20 MÄRZ 2027`, `HERGESTELLT` (made on).
   - Formats it understands: `2027-03-15`, `15/03/2027`, `03.15.27`, `15 MAR 2027`, `MAR 15 2027`, `15MAR27`,
     `2027 MAR 15`, `1ST MAR 2027`, `20270315`, and month-only dates like `12/2027` or `MAR 2027`, which count as
     the end of that month.
   - Common mix-ups are fixed, such as the letter O read as a zero inside a number (`2O27`).
   - When `03/04/2027` could be read either way, both readings are offered. Whichever you tap is remembered on
     that phone and offered first next time.
3. **If nothing is found,** the server tries again:
   - on a cleaned-up copy (background removed, ink darkened)
   - on a contrast-boosted copy
   - with the photo turned sideways (cans and bottles often print the date that way)
4. **The most likely date is filled in.** The other dates it found are shown as buttons, along with the text it
   read.

**When the print is faded or tiny:**
- The page shows the **cleaned-up picture**, which is often easier for you to read too. **Enlarge** lets you
  pinch to zoom.
- **Drag a box** around the date and tap **Read selected part**. That area is cut from the full-resolution
  photo and enlarged before reading, which helps a lot with small print.
- If even that fails, type your best guess. A guess you've checked beats a wrong machine reading.

Tests: [tests/test_dates.py](../tests/test_dates.py).

## Food without a barcode

Tap **Take a photo of the food**. The server compares the photo against a list of foods using
[CLIP](https://github.com/openai/CLIP), an image–text model, and shows the top five guesses. The best guess
fills in the name, type, place and how long it lasts. Tap another guess to switch.

The list it picks from:
- about 170 common foods in [app/food_words.py](../app/food_words.py) (fruit, vegetables, herbs, bread, dairy,
  meat and fish, leftovers), which you can add to;
- **plus every food name you've typed in by hand before**, such as "Bún bò" or "Mom's soup".

Nothing needs training. The model is ViT-L/14, exported to ONNX and run on the CPU
([app/recognize.py](../app/recognize.py)).

## Privacy

| What | Where it goes |
|---|---|
| Barcode numbers | Open Food Facts, for look-ups not yet in your own table |
| Date photos | Only to your server. Read in memory, never saved |
| Food photos | Only to your server. Read in memory, never saved |
| The camera stream | Stays in the phone's browser; only the barcode number it reads is sent |

## Accuracy and limits

These numbers come from small tests during development, not a benchmark:

- **Food recognition:** on 42 photos of everyday foods, the first guess was right 36 times and the right
  answer was in the top three 40 times. The misses were close calls: broccoli vs cauliflower, button vs
  shiitake mushrooms, bell pepper vs chili. The smaller `base` model's first guess was right 30 times, and the
  right answer was in its top three 39 times. Leftovers in
  containers are hard for any model, so typing the name is usually quicker.
- **Faded print:** on 27 generated labels with patchy, faded ink, correct reads went from 2 (photo as taken)
  to 17 (with the clean-up). Dot-matrix and inkjet dates on real packages are the weakest case. If you hit one
  it can't read, the **Text it read** section shows what it saw. Issues with an example are very welcome.
- **Speed:** about 1 s per date photo (more when it has to retry) and about 0.8 s per food photo, on a laptop
  CPU.
