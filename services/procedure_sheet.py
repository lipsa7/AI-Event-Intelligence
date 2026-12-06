"""Who decides, by what test, and what can happen next: a short procedure sheet (v13.33, 6 Dec 2026).

Why
---
Expert comparison of 6 Dec: the one fact that best predicts whether Florida gets its temporary injunction
against OpenAI is the test the court applies - a state enforcing a statute that authorises injunctions
usually need not prove irreparable harm, and the court may excuse the state from posting a bond - and no
idea of the app's 23 Nov test knew it. Research report of 6 Dec (gap table, "procedural knowledge"): build a
one-page sheet per court and motion type, checked once by a lawyer.

Every entry below cites the rule it states. They were written from general legal knowledge, NOT checked by a
lawyer: each record says "not yet checked by a lawyer" until REVIEWED is set to the reviewer's name and date.
Typical times to a ruling are deliberately left out (no reliable figure); the case library and the story
timeline carry real durations. An entry is attached to a story only when the story's text matches all of
its trigger groups.
"""
from __future__ import annotations

import hashlib
from typing import Any, Mapping, Sequence

VERSION = "procedure-sheet-v1"
REVIEWED = ""   # e.g. "checked by <name>, <date>" once a lawyer has read every entry

ENTRIES: tuple[dict[str, Any], ...] = (
    {"id": "FL-TEMP-INJUNCTION",
     "triggers": (("florida",), ("injunction",)),
     "title": "Florida circuit court: temporary injunction",
     "lines": (
         "Who decides: the circuit judge assigned to the case, without a jury.",
         "Usual test: the party asking must show a substantial likelihood of success on the merits, irreparable "
         "harm, no adequate remedy at law, and that the order serves the public interest.",
         "When a statute itself authorises an injunction (FDUTPA, Fla. Stat. s. 501.207, lets the enforcing "
         "authority sue to enjoin a violation), Florida courts generally do not require the state to prove "
         "irreparable harm - the key question becomes whether the statute is likely being violated.",
         "Bond: when the state or its agency asks, the court may require or dispense with a bond (Fla. R. Civ. P. "
         "1.610(b)).",
         "The order must give its reasons and describe exactly what it restrains (Fla. R. Civ. P. 1.610(c)).",
         "Appeal: an order granting or denying a temporary injunction can be appealed at once to the district "
         "court of appeal (Fla. R. App. P. 9.130(a)(3)(B)), which can delay or narrow it."),
     "sources": ("Fla. Stat. s. 501.207", "Fla. R. Civ. P. 1.610", "Fla. R. App. P. 9.130")},
    {"id": "TX-TEMP-INJUNCTION",
     "triggers": (("texas",), ("injunction", "dtpa", "deceptive trade")),
     "title": "Texas district court: temporary injunction",
     "lines": (
         "Who decides: the district judge (a temporary injunction is decided by the judge, after notice and a "
         "hearing).",
         "Usual test: a cause of action, a probable right to the relief sought, and probable, imminent and "
         "irreparable injury (Butnaru v. Ford Motor Co., 84 S.W.3d 198 (Tex. 2002)).",
         "The DTPA lets the Attorney General's consumer protection division seek temporary and permanent "
         "injunctions (Tex. Bus. & Com. Code s. 17.47); when a statute authorises the injunction, Texas courts "
         "have not required the state to prove irreparable harm (State v. Texas Pet Foods, 591 S.W.2d 800 "
         "(Tex. 1979)).",
         "Bond: the state is generally not required to post one (Tex. Civ. Prac. & Rem. Code s. 6.001).",
         "The order must give its reasons, describe the acts restrained in detail, and set the case for trial "
         "(Tex. R. Civ. P. 683).",
         "Appeal: granting or refusing a temporary injunction can be appealed at once (Tex. Civ. Prac. & Rem. Code "
         "s. 51.014(a)(4)); such appeals are accelerated."),
     "sources": ("Tex. Bus. & Com. Code s. 17.47", "Tex. R. Civ. P. 683", "Tex. Civ. Prac. & Rem. Code ss. 6.001, "
                 "51.014", "Butnaru v. Ford Motor Co. (Tex. 2002)", "State v. Texas Pet Foods (Tex. 1979)")},
    {"id": "US-REMOVAL-REMAND",
     "triggers": (("removal", "removed", "remand", "federal court", "state court"),
                  ("attorney general", "state of", "lawsuit", "sued", "sues")),
     "title": "Moving a state's case to federal court (removal) and sending it back (remand)",
     "lines": (
         "A defendant has 30 days after being served to ask to move a case to federal court (28 U.S.C. s. 1446(b)).",
         "A state suing in its own name is not a 'citizen' for diversity, so removal usually needs a federal "
         "question on the face of the complaint; consumer-protection suits under state law are often sent back.",
         "An order sending a case back to state court generally cannot be appealed (28 U.S.C. s. 1447(d)), so the "
         "state-court timetable then resumes."),
     "sources": ("28 U.S.C. ss. 1441, 1446, 1447",)},
    {"id": "US-SPEECH-INJUNCTION",
     "triggers": (("injunction", "enjoin", "order"), ("chatbot", "chatgpt", "ai model", "artificial intelligence",
                                                       "first amendment", "speech")),
     "title": "Orders that restrict what a product may say: the First Amendment question",
     "lines": (
         "A court order that stops speech before it happens is a 'prior restraint' and faces a heavy presumption "
         "against it (Nebraska Press Ass'n v. Stuart, 427 U.S. 539 (1976)); false or misleading commercial speech "
         "has no such protection and can be enjoined.",
         "Whether a chatbot's output is protected speech is unsettled: in Garcia v. Character Technologies "
         "(M.D. Fla. 2025) the judge declined, at the motion-to-dismiss stage, to hold that it is.",
         "So an order aimed at deceptive claims ABOUT a product stands on firmer ground than one controlling what "
         "the product itself says (for example a ban on first-person language)."),
     "sources": ("Nebraska Press Ass'n v. Stuart (1976)", "Garcia v. Character Technologies (M.D. Fla. 2025)")},
    # v13.34 doctrine entries (expert comparison of 6 Dec: Platformer and The Next Web reached their points by
    # knowing which defence falls away for AI-written text and which route goes around it).
    {"id": "US-SECTION-230",
     "triggers": (("chatbot", "chatgpt", "ai model", "artificial intelligence", "platform", "section 230"),
                  ("lawsuit", "sued", "sues", "liability", "liable", "harm", "complaint", "petition")),
     "title": "Section 230: the shield for hosting other people's content",
     "lines": (
         "47 U.S.C. s. 230(c)(1) says an online service is not treated as the publisher of information provided by "
         "ANOTHER information content provider; it has shielded platforms from claims over users' posts.",
         "A chatbot's answer is written by the company's own model, not by a third party, so the shield is widely "
         "expected to fit poorly; no appeals court has settled the question for generative AI output.",
         "In the social media addiction litigation, courts let claims about a platform's own DESIGN (features, "
         "defaults, age checks) go forward while barring claims about third-party content - the route most AI "
         "suits now follow."),
     "sources": ("47 U.S.C. s. 230", "In re Social Media Adolescent Addiction (N.D. Cal. 2023)")},
    {"id": "US-PRODUCT-DESIGN-DEFECT",
     "triggers": (("design", "defect", "product liability", "negligen", "failure to warn"),
                  ("chatbot", "chatgpt", "ai model", "artificial intelligence", "platform", " app ")),
     "title": "Product liability: design defect and failure to warn",
     "lines": (
         "Product liability lets an injured person recover for a defective design or a missing warning without "
         "proving the maker intended harm; it applies to 'products', and whether software or a chatbot is a product "
         "is unsettled.",
         "In Garcia v. Character Technologies (M.D. Fla. 2025) the judge let product-liability claims against a "
         "chatbot app proceed past the motion to dismiss - an early-stage ruling, not a finding of liability.",
         "If chatbots are treated as products, a company's own safety warnings and known failure reports become "
         "central evidence of what it knew."),
     "sources": ("Garcia v. Character Technologies (M.D. Fla. 2025)",)},
    {"id": "US-STATE-UDAP-ENFORCEMENT",
     "triggers": (("deceptive", "unfair", "consumer protection", "dtpa", "fdutpa", "consumer fraud"),
                  ("attorney general", "state of", "ag ")),
     "title": "State consumer-protection enforcement (deceptive and unfair practices)",
     "lines": (
         "When an attorney general enforces a state deceptive-practices law, the state generally does not have to "
         "prove that any consumer relied on the statement or lost money - only that the practice was deceptive or "
         "unfair (elements differ by state).",
         "Remedies are set by each statute: civil penalties per violation (the amount and how violations are counted "
         "differ by state), injunctions, and restitution; counting every user or every statement as a violation is "
         "what makes totals large.",
         "Public safety claims ('safe', 'protects teens') are representations that can be tested against the "
         "company's own internal records in discovery."),
     "sources": ("State UDAP statutes (e.g. Tex. Bus. & Com. Code s. 17.47; Fla. Stat. s. 501.207)",)},
)


def _text(value: Any) -> str:
    return " ".join(str(value or "").split()).casefold()


def matching(story_text: str, entries: Sequence[Mapping[str, Any]] = ENTRIES) -> list[Mapping[str, Any]]:
    text = _text(story_text)
    return [e for e in entries if all(any(word in text for word in group) for group in e["triggers"])]


def records(entries: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    checked = REVIEWED or "not yet checked by a lawyer"
    out = []
    for entry in entries:
        text = (f"Procedure ({entry['title']}; {checked}; rules cited: {'; '.join(entry['sources'])}): "
                + " ".join(entry["lines"]))
        key = hashlib.sha1((VERSION + entry["id"]).encode("utf-8")).hexdigest()[:12].upper()
        out.append({
            "evidence_id": f"EVID-PROCEDURE-{entry['id']}-{key}", "source_id": "PROCEDURE-SHEET", "event_id": "",
            "evidence_type": "procedure_rule", "text": text, "source_excerpt": text, "claim": text,
            "source_url": "", "gap_type": "rules", "analytical_context_only": True, "direct_event_evidence": False,
            "admission_status": "admitted", "claim_status": "reference_rule",
            "structured_payload": {"analytical_context_only": True, "retrieved_by": VERSION,
                                   "reviewed": bool(REVIEWED),
                                   "prohibited_uses": ["observed_event_count", "court_finding"]},
        })
    return out


def prompt_block(recs: Sequence[Mapping[str, Any]]) -> str:
    if not recs:
        return ""
    return ("PROCEDURE AND DOCTRINE - who decides, the test the court applies, which defences apply, and what can "
            "happen next (cite the PROCEDURE id; general rules, not facts about this case):\n" + "\n".join(f"- [{r['evidence_id']}] {r['text']}" for r in recs)
            + "\nUse these to say which side the test favours, what the next step is and who takes it.")


def build(story_text: str) -> dict[str, Any]:
    recs = records(matching(story_text))
    return {"records": recs, "block": prompt_block(recs),
            "receipt": {"version": VERSION, "entries": [r["evidence_id"] for r in recs], "reviewed": bool(REVIEWED)}}
