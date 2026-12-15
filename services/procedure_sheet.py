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

VERSION = "procedure-sheet-v3"   # v13.39: eight entries for regulation, merger, export, launch and earnings stories;
# v13.42.1: EU and UK merger review clocks
# v13.42.5 (owner, 7 Dec: "you know what the facts are, why wait for a lawyer"): every entry was checked on
# 7 Dec 2026 - the uncertain points against court decisions and official records (Florida FDUTPA injunction
# standard; CMA statutory Phase 2 fast track from 1 Jan 2025; Section 230 and generative AI as of 2026; EO 14365 at
# 90 FR 58499), the rest against the rule texts cited. The Florida line was corrected (the AG need not show
# irreparable harm, an inadequate remedy or the public interest) and a 2026 Section 230 ruling added.
# It is still not a lawyer's review: how a court applies a test to a new case is judgement, not a rule text.
REVIEWED = ("rules checked 7 Dec 2026 against court decisions and official texts; Garcia settlement added 14 Dec 2026 "
            "(court's order of dismissal on settlement, M.D. Fla. No. 6:24-cv-01903); Bouck appeal and the adopted AI Act "
            "omnibus added 15 Dec 2026; not a lawyer's review")

ENTRIES: tuple[dict[str, Any], ...] = (
    {"id": "FL-TEMP-INJUNCTION",
     "triggers": (("florida",), ("injunction",)),
     "title": "Florida circuit court: temporary injunction",
     "lines": (
         "Who decides: the circuit judge assigned to the case, without a jury.",
         "Usual test: the party asking must show a substantial likelihood of success on the merits, irreparable "
         "harm, no adequate remedy at law, and that the order serves the public interest.",
         "When the Attorney General sues under FDUTPA (Fla. Stat. s. 501.207 authorises the enforcing authority to "
         "seek an injunction), the AG does not have to show irreparable harm, lack of an adequate legal remedy or the "
         "public interest - only a clear legal right, that is a substantial likelihood of success on the FDUTPA claim "
         "(Florida district courts of appeal, e.g. 4th DCA 2016 and 3d DCA 2000) - so the hearing turns on whether "
         "the practice is likely deceptive or unfair.",
         "Bond: when the state or its agency asks, the court may require or dispense with a bond (Fla. R. Civ. P. "
         "1.610(b)).",
         "The order must give its reasons and describe exactly what it restrains (Fla. R. Civ. P. 1.610(c)).",
         "Appeal: an order granting or denying a temporary injunction can be appealed at once to the district "
         "court of appeal (Fla. R. App. P. 9.130(a)(3)(B)), which can delay or narrow it."),
     "sources": ("Fla. Stat. s. 501.207", "Fla. R. Civ. P. 1.610", "Fla. R. App. P. 9.130",
                 "Fla. 4th DCA 2016 (case 4D16-346): AG need not show irreparable harm, adequate remedy or public interest")},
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
         "(M.D. Fla. 2025) the judge declined, at the motion-to-dismiss stage, to hold that it is. The case "
         "settled (notice of resolution 7 Jan 2026; dismissed on settlement), so no appeals court will review that "
         "ruling - it stays a single trial-court decision.",
         "So an order aimed at deceptive claims ABOUT a product stands on firmer ground than one controlling what "
         "the product itself says (for example a ban on first-person language)."),
     "sources": ("Nebraska Press Ass'n v. Stuart (1976)", "Garcia v. Character Technologies (M.D. Fla. 2025; settled Jan 2026, M.D. Fla. No. 6:24-cv-01903)")},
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
         "expected to fit poorly; no appeals court has settled the question for generative AI output, and a district "
         "court refused the shield where a platform's own generative AI allegedly wrote the content (Bouck v. Meta "
         "Platforms, N.D. Cal. 24 Mar 2026, at the motion-to-dismiss stage; the case was later dismissed on other "
         "grounds, as preempted by federal securities law, June 2026 - Eric Goldman's Technology & Marketing Law Blog; "
         "the plaintiffs appealed to the Ninth Circuit, No. 26-4429, filed 13 Jul 2026, so the Section 230 ruling may "
         "still be reviewed).",
         "In the social media addiction litigation, courts let claims about a platform's own DESIGN (features, "
         "defaults, age checks) go forward while barring claims about third-party content - the route most AI "
         "suits now follow."),
     "sources": ("47 U.S.C. s. 230", "In re Social Media Adolescent Addiction (N.D. Cal. 2023)",
                 "Bouck v. Meta Platforms, 2026 WL 810036 (N.D. Cal. Mar. 24, 2026)")},
    {"id": "US-PRODUCT-DESIGN-DEFECT",
     "triggers": (("design", "defect", "product liability", "negligen", "failure to warn"),
                  ("chatbot", "chatgpt", "ai model", "artificial intelligence", "platform", " app ")),
     "title": "Product liability: design defect and failure to warn",
     "lines": (
         "Product liability lets an injured person recover for a defective design or a missing warning without "
         "proving the maker intended harm; it applies to 'products', and whether software or a chatbot is a product "
         "is unsettled.",
         "In Garcia v. Character Technologies (M.D. Fla. 2025) the judge let product-liability claims against a "
         "chatbot app proceed past the motion to dismiss - an early-stage ruling, not a finding of liability; the "
         "case settled in January 2026, so the ruling was never tested on appeal.",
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
    # v13.39 (research report of 7 Dec, "which existing stages ... need a per-type version"): procedure for the
    # other story types. Same caveat: written from the report and general knowledge, not checked by a lawyer.
    {"id": "US-APA-RULEMAKING",
     "triggers": (("proposed rule", "final rule", "interim final", "rulemaking", "rule making", "notice of proposed",
                   "federal register"),),
     "title": "US agency rulemaking",
     "lines": (
         "Stages: proposed rule (a Notice of Proposed Rulemaking opens public comment) -> final rule -> effective "
         "date; an interim final rule takes effect before comment is taken.",
         "The agency must have authority from a statute and, for most rules, give notice and take comment "
         "(5 U.S.C. 553); a rule can be challenged in court as beyond that authority or as arbitrary.",
         "Congress can disapprove a new rule under the Congressional Review Act (5 U.S.C. 801-808).",
         "The Federal Register document gives the effective date, the comment deadline and the CFR sections amended - "
         "the facts a forecast about the rule resolves on."),
     "sources": ("5 U.S.C. 553", "5 U.S.C. 801-808", "Federal Register API")},
    {"id": "EU-LEGISLATIVE",
     "triggers": (("ai act", "omnibus", "european commission", "eu commission", "regulation (eu)", "directive",
                   "official journal", "eur-lex"),),
     "title": "EU legislation and amendment",
     "lines": (
         "Stages: Commission proposal -> Parliament and Council positions and agreement (trilogue) -> publication in "
         "the Official Journal -> the application dates written in the act.",
         "A postponement is itself legislation: until it is adopted and published, the original dates still apply, "
         "so duties can technically apply while a delay is being debated (research report of 7 Dec, Timelex).",
         "Duties that an amending act does not name stay on their original dates (Jones Walker on the AI Act "
         "omnibus: most Article 50 transparency duties stayed on 2 Aug 2026).",
         "The AI Act omnibus was adopted (Council 29 Jun 2026, Official Journal 24 Jul 2026, in force 27 Jul 2026): "
         "stand-alone high-risk (Annex III) duties move to 2 Dec 2027 and high-risk AI in regulated products (Annex I) to "
         "2 Aug 2028; Article 50 applies from 2 Aug 2026, except that the Article 50(2) marking of AI-generated content "
         "has until 2 Dec 2026 for systems placed on the market before 2 Aug 2026 (Cooley, Orrick, Ropes & Gray, Jul-Aug "
         "2026)."),
     "sources": ("EUR-Lex", "Regulation (EU) 2024/1689 (AI Act)")},
    {"id": "US-EXECUTIVE-ACTION-AUTHORITY",
     "triggers": (("executive order", "grant condition", "funding condition", "preempt", "licence condition", "policy statement",
                   "license condition", "revenue share", "revenue-share"),),
     "title": "Authority test for government action that is not a court ruling",
     "lines": (
         "Executive order: directs federal agencies; it does not by itself preempt state law - its bite comes "
         "through the instruments it orders (Lawfare; Institute for Law & AI, Dec 2025).",
         "Grant or funding condition: must be authorised by the spending statute and stated clearly in advance; "
         "the Institute for Law & AI ranks the order's grant conditions as the lever with the most potential.",
         "Licence condition: a payment attached to an export licence can be challenged as an unauthorised tax "
         "(Lawfare, on the Export Clause); a challenge targets the condition, not the technical decision.",
         "Agency policy statement or guidance: states how an agency means to act; unlike a rule made with notice and "
         "comment it does not bind the public by itself (5 U.S.C. 553 exempts general statements of policy).",
         "Preemption claim: needs a statute or a valid regulation that names what it displaces.",
         "Who can sue: the parties that bear the condition or lose the funding."),
     "sources": ("EO 14365 (90 FR 58499)", "U.S. Const. art. I, s. 9, cl. 5 (Export Clause)")},
    {"id": "US-HSR-REVIEW",
     "triggers": (("hsr", "hart-scott", "premerger", "early termination", "second request", "acqui-hire",
                   "acquihire", "merger review", "antitrust review"),),
     "title": "US merger notification and review (Hart-Scott-Rodino)",
     "lines": (
         "Large deals must notify the FTC and DOJ and wait 30 days before closing; early termination ends the wait "
         "early and is published; a second request extends the review.",
         "Filing thresholds are adjusted every year - take the current figure from the FTC or the CFR, not from "
         "press.",
         "A deal structured to avoid filing (a licence plus hiring, a minority stake) can be tested under the "
         "avoidance rule, 16 CFR 801.90, separately from whether it harms competition - the two answers can differ "
         "(HSF Kramer, May 2026)."),
     "sources": ("15 U.S.C. 18a", "16 CFR 801-803", "16 CFR 801.90")},
    {"id": "EU-MERGER-REVIEW",   # v13.42.1 (report of 7 Dec: statutory clocks for EC and CMA reviews)
     "triggers": (("european commission", "eu merger", "merger regulation", "dg comp", "brussels", "phase ii",
                   "phase 2", "form co"), ("merger", "acqui", "deal", "takeover", "concentration")),
     "title": "EU merger review (EU Merger Regulation, Council Regulation 139/2004)",
     "lines": (
         "A deal above the EU turnover thresholds is notified to the Commission and may not close before clearance.",
         "Phase I: 25 working days from notification, 35 if the parties offer remedies or a member state asks for "
         "the case to be referred (Art. 10(1)); more than 90% of cases end in Phase I.",
         "Phase II, opened when the Commission has serious doubts: 90 working days, 105 if remedies are offered "
         "from working day 55, and up to 20 more at the parties' request or with their agreement (Art. 10(3)); the "
         "clock stops while the Commission waits for information it ordered.",
         "Outcomes: clearance, clearance with remedies, or prohibition; appeal to the General Court within two months."),
     "sources": ("Council Regulation (EC) 139/2004, Art. 6, 8, 10", "European Commission, Mergers: procedures",
                 "Chambers Merger Control 2026 (EU)")},
    {"id": "UK-CMA-MERGER-REVIEW",
     "triggers": (("cma", "competition and markets authority"), ("merger", "acqui", "deal", "takeover", "phase")),
     "title": "UK merger review (Competition and Markets Authority)",
     "lines": (
         "Notification is voluntary, but the CMA can call in a deal itself and order it held separate.",
         "Phase 1: 40 working days from the CMA's confirmation that it has the information it needs (Enterprise Act "
         "2002 s. 34ZA); if it finds a realistic prospect of a substantial lessening of competition, the parties have "
         "5 working days to offer undertakings in lieu of a reference.",
         "Phase 2: 24 weeks from the reference, extendable by up to 8 weeks for special reasons (s. 39); after a "
         "finding against the deal, 12 weeks (plus up to 6) to impose remedies. A statutory fast track to Phase 2 "
         "applies where Phase 1 began on or after 1 Jan 2025 (CMA2 guidance, 2025 revision)."),
     "sources": ("Enterprise Act 2002 ss. 34ZA, 39, 41A", "CMA2 Mergers: guidance on jurisdiction and procedure",
                 "GOV.UK, Mergers: how to notify the CMA")},
    {"id": "US-TUNNEY-ACT",
     "triggers": (("tunney", "consent decree", "proposed final judgment", "competitive impact statement"),),
     "title": "Court review of a DOJ antitrust settlement (Tunney Act)",
     "lines": (
         "DOJ publishes the proposed final judgment and a competitive impact statement, takes public comment, and "
         "the court decides whether the settlement is in the public interest (15 U.S.C. 16(b)-(e)).",
         "The test asks whether the remedy fails the public, not whether the deal was reached cleanly - a judge "
         "troubled by the process can still approve (ABA Antitrust Section on HPE/Juniper)."),
     "sources": ("15 U.S.C. 16",)},
    {"id": "US-EXPORT-CONTROLS",
     "triggers": (("export control", "entity list", "eccn", "foreign direct product", "de minimis", "bureau of industry",
                   "affiliates rule", "export licen"),),
     "title": "US export controls (Export Administration Regulations)",
     "lines": (
         "Items are controlled by Export Control Classification Number (ECCN; e.g. 3A090 for advanced AI chips); the "
         "rules are in the EAR, 15 CFR 730-774, and change by BIS rules in the Federal Register.",
         "Reach abroad: the foreign-direct-product rule (foreign goods made with US technology), de minimis (control "
         "by US content share), General Prohibition 10 (no dealing in illegally exported items), and the Entity List "
         "(restricted foreign parties).",
         "A licence can carry conditions; a suspension or pause has an end date in the Federal Register notice, "
         "which a forecast resolves on."),
     "sources": ("15 CFR 730-774", "Federal Register (BIS rules)", "Consolidated Screening List")},
    {"id": "AI-LAUNCH-LIFECYCLE",
     "triggers": (("launch", "model card", "system card", "general availability", "open-weight", "open weight",
                   "per million tokens", "pricing"), ("model", "api", "ai ")),
     "title": "AI model launch lifecycle",
     "lines": (
         "Stages: announcement -> model card or technical report -> general availability -> price page -> "
         "deprecation; each stage leaves a public record (card, paper, price page) a forecast can resolve on.",
         "In the EU, providers of new general-purpose models must publish a summary of training data from 2 Aug 2025 "
         "(AI Act), and signing the GPAI Code of Practice shows compliance but does not presume it (Skadden, Aug 2025)."),
     "sources": ("Regulation (EU) 2024/1689, Art. 53",)},
    {"id": "US-SEC-REPORTING",
     "triggers": (("10-k", "10-q", "8-k", "s-1", "earnings", "ipo", "capex", "lease", "remaining performance"),),
     "title": "US company reporting and the notes that carry the money",
     "lines": (
         "Material events go in an 8-K (generally within four business days, Form 8-K General Instruction B.1); "
         "results in the 10-Q and 10-K; an IPO in the S-1; each is on EDGAR with XBRL-tagged figures.",
         "Leases signed but not yet commenced are disclosed in the lease note, not on the balance sheet (ASC 842); "
         "whether a financing vehicle is consolidated turns on the variable-interest rules (ASC 810) - the two notes "
         "where off-balance-sheet exposure shows (Moody's, IFR, New Constructs).",
         "A company's own metric (e.g. capex including finance-lease additions) is defined in the filing; check the "
         "definition before comparing periods."),
     "sources": ("Form 8-K General Instructions", "ASC 842", "ASC 810", "SEC EDGAR")},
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
