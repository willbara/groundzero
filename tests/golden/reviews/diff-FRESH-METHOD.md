# Fresh-article test of the agreed link rules: method

Fixed 2026-11-25, before any extraction on these stories and before their text was read for this test. The pass marks
are Claude's; the user asked for the test and has not set or reviewed them.

## Sample
Every story in a snapshot of the live inbox (`data/cmp-fresh.db`) with at least 5 independent sources and 2 or more
readable articles, in the app's 72 h window, with **no article from `corpus.db` or `cluster-test.db`** (the sets the
comparison was developed on): 61 stories, 332 articles. Nothing is hand-picked. Most of these articles are also in
sets used to tune or test **grouping**, so grouping may look better here than on unseen news.

Extraction: the app's own code, prompt v4, 1000-token cut, one article per outlet and at most 6, seed 42, GPU build.
One seed. This is a development test, **not** the final test.

## Variants, all from the same extraction
- **A, today:** matched rows and "figures differ" cards as the app builds them.
- **B, quote matching:** today's grouping step (`diff._groups`, threshold 0.88, one sentence per outlet) run over facts,
  claims and moved statements together, **without** the rule that keeps apart sentences with no number in common.
  Only its links with at least one claim or moved statement count as B's.
- **C, no number rule:** the same grouping over facts only, without that rule. Only links A lacks count as C's.

A link is two outlets' source sentences shown together. Each distinct link is judged once. Links from all variants are
**shuffled and judged without showing which variant made them** (a claim's wording can still hint at it).

## Judged per link
- **Relation:** P same point (what at least one sentence mainly says is also stated, disputed or qualified by the
  other); S shared detail (a specific fact is in both, but isn't the point of either, or their points differ);
  T only the overall story in common; X different story.
- **Difference** on something both address: status, number, certainty, denial or response, or none.
- **Useful** (yes or no): reading the two together tells a reader something about how the outlets report a point: that
  both report it, how they differ on it, or what one adds to it. No: nothing is learned from seeing them side by side,
  or the pairing suggests a connection that isn't there.

Per story: does a matched row (A) cover the story's main event; if not, does a B link?

## Pass marks
1. **Exact words (firm):** every shown sentence is an exact slice of an article from the outlet named (code check).
   No failures.
2. **Different story:** no X links.
3. **Topic guide:** T + X at most 5% of distinct links: for A, and for the links B and C each add.
4. **Is the middle version the right guide?** Yes if at least two thirds of S links are useful (the strict version
   would punish useful links) **and** under half of T links are useful (the loose version would accept mostly useless
   ones). Strict is better if under half of S links are useful. Looser is better if half or more of T links are useful.
   Anything else is unclear. With fewer than 5 links of a kind, that half of the question is unanswered.
5. **B and C worth taking further:** each passes marks 2 and 3 on the links it adds, and at least 80% of those are
   useful.
6. **Highlighting** (offline imitation, nothing built). A link is marked if (a) both sentences hold numbers and the
   sets differ (`verify.nums_in`), or (b) one sentence holds a word from a group below and the other holds none from
   that group. Pass: it marks at least 70% of links judged to differ, **and** at least half the links it marks really
   differ.
   - planned or possible: plan, plans, planned, set to, expected, will, would, may, might, could, proposed, proposes,
     considering, preparing, scheduled, intends, aims, potentially, possible, possibly
   - hedged or claimed: reportedly, allegedly, alleged, alleges, alleging, claims, claimed, according to, suspected
   - denied or disputed: denies, denied, deny, disputes, disputed, rejects, rejected, refutes

Also reported: how many stories get any matched row, links per story, wrong or missing speaker names on B's links,
and a random 25 links for the user to spot-check.

## Limits known beforehand
Claude judges, and Claude wrote the comparison and these marks. Links from one story are not independent. One seed.
The GPU build is not the target computer.
