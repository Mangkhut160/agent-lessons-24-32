"""Offline index builder for Few-shot and entity-value retrieval."""

from __future__ import annotations

import os


def main() -> None:
    os.environ["CHATBI_FEWSHOT_REBUILD"] = "1"
    os.environ["CHATBI_PROPER_NOUN_REBUILD"] = "1"

    from chatbi.fewshot.examples import FEW_SHOT_EXAMPLES
    from chatbi.fewshot.proper_nouns import build_proper_noun_index
    from chatbi.fewshot.selector import build_few_shot_selector

    print(f"Building Few-shot index: {len(FEW_SHOT_EXAMPLES)} examples")
    build_few_shot_selector()
    print("Few-shot index ready")

    vectorstore = build_proper_noun_index()
    if vectorstore is None:
        print("Proper-noun index disabled or empty")
    else:
        print("Proper-noun index ready")


if __name__ == "__main__":
    main()
