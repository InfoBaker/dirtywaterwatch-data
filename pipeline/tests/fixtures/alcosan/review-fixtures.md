# ALCOSAN review regression fixtures

These excerpts come from the public responses saved on Nov. 28, 2026, during the
ALCOSAN history build. They contain utility advisories, dates and notification
identifiers, with no private-person contact or address fields. Each JSON entry
keeps its source URL. The tests make no network requests.

- `season-gap.json`: the final 2018 effective row (Oct. 31, 4:47 p.m., page 11)
  and the first ceased notification in 2019 (333568635085207).
- `july-2023.json`: notifications 1044812535023038, 1044949973979148 and
  1044812535060897, including the source's malformed 02023 and 2033 strings.
- `july-2023-published.json`: the two saved feed records produced from those
  notifications before reconciliation; used to verify that published IDs survive.
- `cache-2024.json`: the complete saved 2024 document cache, 94 source entries
  grouping into 52 advisories. The full year's entries are needed to prove that
  a partial refresh retains every previously published advisory.
- `2024-first-page.pdf`: page 1 extracted without content edits from the saved
  [2024 ALCOSAN PDF](https://www.alcosan.org/docs/default-source/cso-advisories/cso-2024.pdf?sfvrsn=3a69c8bd_1).
  It parses as 13 notification entries / 11 advisories. The page was rendered
  with PDFKit and visually checked against its extracted notification text.
- `soak-redesign-2026-12.html`: the redesigned SOAK log, page 1 of
  https://www.alcosan.org/clean-water-plan/sewer-overflow-advisories as served on
  Dec. 6, 2026 (01:55Z, direct, 99,439 bytes): the five newest messages, each a
  `<details class="cso-update">` with a "Published" stamp. Page head, icons and
  most pager links are cut; the message markup is unchanged.
