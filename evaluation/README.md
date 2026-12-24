# Labelling set

50 real businesses used to measure how often the product's judgement matches a person's.
The list and the labels stay in `private/`, which Git ignores. Only totals are published.

## Label them

1. Open `label-form.html` in a browser (double-click it).
2. Load `private/businesses.csv`.
3. For each business, open its website, then choose fit, opportunity and status. Choices are
   saved in the browser as you go, so you can stop and come back.
4. Press **Export labels.csv** and save the file into `private/`.

Label without looking at what the product says about the same business.

## The set

- Service being sold: website design and development, with online enquiry, booking or ordering.
  Quality runs must use a service profile that says the same.
- 35 with a readable website, 10 with no website listed, 5 whose site cannot be read.
- 30 marked `tune` (used to improve the product) and 20 marked `final` (kept for the result),
  split at random with a fixed seed, in the same proportions for each type.
- Sources: one OpenStreetMap query (© OpenStreetMap contributors, ODbL); each row records its
  element. Readability was checked with the product's own fetcher.
