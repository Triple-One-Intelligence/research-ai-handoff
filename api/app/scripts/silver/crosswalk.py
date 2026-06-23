# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Unified research-output type vocabulary (see docs/output-type-crosswalk.md).

Validated against 61,913 DOI-matched Pure/OA pairs: 86.3% identical after
mapping; conflicts resolve Pure-wins except OA `review` upgrades Pure `article`.
"""

# (unified_type, is_research_output)
PURE_TYPE_MAP = {
    "contributiontojournal/article":          ("article", True),
    "contributiontojournal/scientific":       ("review", True),           # Literature review
    "contributiontojournal/systematicreview": ("review", True),           # Review article
    "contributiontojournal/shortsurvey":      ("review", True),
    "contributiontojournal/conferencearticle":("conference-paper", True),
    "contributiontobookanthology/conference": ("conference-paper", True),
    "contributiontoconference/paper":         ("conference-paper", True),
    "bookanthology/book":                     ("book", True),
    "bookanthology/registered_report":        ("article", True),
    "bookanthology/anthology":                ("edited-book", True),      # Book editing
    "contributiontobookanthology/chapter":    ("book-chapter", True),
    "contributiontobookanthology/entry":      ("book-chapter", True),
    "contributiontojournal/book":             ("editorial-material", False),  # Book/Film/Article review
    "bookanthology/commissioned":             ("report", True),           # Report
    "memorandum/academicmemorandum":          ("case-note", True),
    "contributiontojournal/case_note":        ("case-note", True),
    "contributiontobookanthology/case_note":  ("case-note", True),
    "thesis/doc1":                            ("dissertation", True),
    "thesis/doc2":                            ("dissertation", True),
    "thesis/doc3":                            ("dissertation", True),
    "thesis/doc4":                            ("dissertation", True),
    "workingpaper/preprint":                  ("preprint", True),
    "workingpaper/workingpaper":              ("preprint", True),
    "workingpaper/discussionpaper":           ("preprint", True),
    "nontextual/database":                    ("dataset", True),
    "nontextual/software":                    ("software", True),
    "patent/patent":                          ("patent", True),
    "contributiontoconference/abstract":      ("abstract", False),
    "contributiontojournal/abstract":         ("abstract", False),
    "contributiontoconference/poster":        ("abstract", False),
    "contributiontojournal/editorial":        ("editorial-material", False),
    "contributiontojournal/comment":          ("editorial-material", False),
    "contributiontojournal/letter":           ("editorial-material", False),
    "contributiontojournal/special":          ("editorial-material", False),
    "contributiontobookanthology/foreword":   ("editorial-material", False),
    "bookanthology/inaugural":                ("other", False),
    "nontextual/web":                         ("other", False),
    "nontextual/digitalorvisualproducts":     ("other", False),
    "nontextual/performance":                 ("other", False),
    "nontextual/exhibition":                  ("other", False),
    "nontextual/artefact":                    ("other", False),
    "nontextual/design":                      ("other", False),
    "othercontribution/other":                ("other", False),
    "contributiontoconference/other":         ("other", False),
}

OA_TYPE_MAP = {
    "article":      ("article", True),
    "review":       ("review", True),
    "book-chapter": ("book-chapter", True),
    "book":         ("book", True),
    "preprint":     ("preprint", True),
    "dissertation": ("dissertation", True),
    "dataset":      ("dataset", True),
    "report":       ("report", True),
    "letter":       ("editorial-material", False),
    "editorial":    ("editorial-material", False),
    "erratum":      ("editorial-material", False),
    "peer-review":  ("editorial-material", False),
    "paratext":     ("other", False),
    "other":        ("other", False),
    "reference-entry": ("book-chapter", True),
    "standard":     ("other", False),
    "supplementary-materials": ("other", False),
    "retraction":   ("editorial-material", False),
}

FAMILY = {  # unified type -> node family label
    "dataset": "Dataset",
    "software": "Software",
}


def unify(pure_unified: str | None, oa_unified: str | None) -> str | None:
    """Pure wins; single upgrade: Pure article + OA review -> review."""
    if pure_unified and oa_unified:
        if pure_unified == "article" and oa_unified == "review":
            return "review"
        return pure_unified
    return pure_unified or oa_unified
