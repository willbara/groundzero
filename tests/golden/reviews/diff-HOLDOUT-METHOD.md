# Holdout test of the three removal rules: method

Fixed 2026-11-25 11:10 PM CST, before these stories were extracted or their text read for the comparison.
Claude set the rules and the marks (the user handed the comparison over).

## Rules under test, frozen
`gz/pipeline/related.py` (SHA-256 f4c672fde9b424c5b8ea093b5bffc643a166389dc3ee5f53bef33f32215c981c) and `gz/pipeline/verify.py` (069dd263f09d7fda2bb465d15a2befc05dd7a3d9fa77b43565102e83ff3bfc62): a line with no specific point in common
with the rest of its match leaves it (rare-word score under 0.07); no "figures differ" card is shown; a claim's
speaker is shown only if its sentence shows that name speaking. **Nothing is tuned after the first holdout result.**

## Sample
Every story in the frozen snapshot `data/cmp-fresh.db`, as of the snapshot, with **3 or 4** independent sources and 2 or
more readable articles, with no article from `corpus.db` or `cluster-test.db` and none in the 61 development stories.
The development stories had 5 or more sources, so these are smaller stories: fewer outlets per match. Most of their
articles are also in grouping sets. Prompt v4, 1000 tokens, up to 6 articles, seed 42, GPU.

## Judging
Claude judges every link **today's code without the new rules** would show in matched rows, shuffled within each story,
without knowing which the rules keep. Relation as before: P same point; S shared detail; T only the overall story;
X different story. Speakers: every name today's code would show on a claim is judged right or wrong from the claim's
source sentence and article, before the new rule is applied.

## Pass marks
1. Every shown sentence is an exact slice of an article from the outlet named. No failures.
2. After the rules, T + X is at most 5% of links.
3. After the rules, no X link.
4. The rules keep at least 70% of the P links.
5. After the rule, no wrong speaker name is shown, and at least 40% of the right names remain.

Also reported: stories with a matched row before and after; the cards the old code would have shown; and, for scale,
the strict reading (S counted as off topic).

## Limits known beforehand
One judge, who wrote the rules. One seed, GPU. One day of news. Smaller stories than in development.
