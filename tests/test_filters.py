import unittest

from radar.config import load_config
from radar.filters import Classifier, _any, extract_experience, extract_requirements, extract_summary
from radar.models import Job


def J(title, loc="Tel Aviv, Israel", desc="", **kw):
    return Job(company_id="x", company="X", job_id="1", title=title, url="http://x", location=loc, description=desc, **kw)


class TestExperience(unittest.TestCase):
    def test_required_years(self):
        yrs, snip, opt = extract_experience("We need:\n• 3+ years of backend experience\n• BSc in CS")
        self.assertEqual(yrs, 3)
        self.assertIn("3+ years", snip)

    def test_hebrew_years_without_adjacent_experience_word(self):
        self.assertEqual(extract_experience("ניסיון מוכח של מעל 3 שנים בפיתוח תוכנה – חובה.")[0], 3)
        self.assertEqual(extract_experience("ניסיון מעשי של לפחות 4 שנים בפיתוח Java")[0], 4)

    def test_hebrew_years_with_role_or_short_spelling(self):
        # Yael Group, Dec 2026: no "ניסיון" at all, and the short spelling "נסיון"
        text = "דרישות התפקיד\n• לפחות 4 שנים כמפתח/ תוכנה\n• לפחות שנתיים ניסיון בפיתוח Frontend"
        self.assertEqual(extract_experience(text)[0], 4)
        self.assertEqual(extract_experience("• 4 שנות נסיון לפחות בפיתוח תוכנה")[0], 4)
        self.assertEqual(extract_experience("• 3 שנים בפיתוח צד שרת")[0], 3)
        # a "days a year" line is not a requirement
        self.assertIsNone(extract_experience("• מערכת זמינה 24/7, 365 ימים בשנה.")[0])

    def test_company_history_is_not_a_requirement(self):
        text = ("With over 40 years of semiconductor process control experience, chipmakers around the globe rely on KLA.\n"
                "Mandatory:\n• software design skills\n• 2+ years of C# experience")
        self.assertEqual(extract_experience(text)[0], 2)

    def test_range_uses_lower_bound(self):
        yrs, _, _ = extract_experience("1-3 years of experience in software development")
        self.assertEqual(yrs, 1)

    def test_preferred_is_not_required(self):
        txt = "Requirements:\n• BSc in CS\nNice to have:\n• 4 years of experience with Kubernetes"
        yrs, _, opt = extract_experience(txt)
        self.assertIsNone(yrs)
        self.assertEqual(opt, [4])

    def test_inline_preferred(self):
        yrs, _, opt = extract_experience("2 years of experience in Python is an advantage.")
        self.assertIsNone(yrs)
        self.assertEqual(opt, [2])

    def test_unrelated_years_ignored(self):
        yrs, _, _ = extract_experience("Founded 10 years ago, we are a leading company.")
        self.assertIsNone(yrs)

    def test_word_numbers(self):
        yrs, _, _ = extract_experience("Minimum of two years experience in security research")
        self.assertEqual(yrs, 2)

    def test_hebrew(self):
        self.assertEqual(extract_experience("נדרש ניסיון של 3 שנים בפיתוח צד שרת")[0], 3)
        self.assertEqual(extract_experience("שנתיים ניסיון בפיתוח")[0], 2)
        self.assertEqual(extract_experience("2-3 שנות ניסיון בפיתוח")[0], 2)

    def test_max_across_mandatory(self):
        yrs, _, _ = extract_experience("• 1 year of experience in Python\n• 5 years of experience in software development")
        self.assertEqual(yrs, 5)

    def test_up_to_is_ceiling(self):
        yrs, _, _ = extract_experience("Suitable for candidates with up to 2 years of experience")
        self.assertIsNone(yrs)


class TestHebrewYearsAndRequirements(unittest.TestCase):
    def test_hebrew_year_phrasings(self):
        cases = {"✔️ ניסיון של מעל 3 שנים לפחות בתפקיד DevOps בארגון גדול.": 3, "ניסיון של שנה ומעלה בפיתוח WEB – חובה.": 1,
                 "שלוש שנות ניסיון בפיתוח Java": 3, "ניסיון של כ-5 שנים בפיתוח": 5, "ניסיון של יותר מ-3 שנים בפיתוח": 3,
                 "לפחות שנה ניסיון מעשי בתחום ה-SOC": 1, "ניסיון של שנתיים לפחות ב-Python": 2, "ניסיון בעבודה עם Linux": None}
        for text, years in cases.items():
            self.assertEqual(extract_experience(text)[0], years, text)

    def test_advantage_applies_only_to_its_own_clause(self):
        cases = {"4+ years of proven experience working with Linux (Debian/Ubuntu preferred).": 4,
                 "לפחות 5 שנות ניסיון בניהול והגדרת מתגים ונתבים, יתרון ל-Cisco - חובה": 5,
                 "3 years of experience with Kubernetes - an advantage": None,
                 "ניסיון של שנתיים ב-Python יהווה יתרון": None,
                 "2+ years of experience in Python, Java is a plus": 2,
                 "5+ years of experience in backend development, an advantage for Go": 5}
        for text, years in cases.items():
            self.assertEqual(extract_experience(text)[0], years, text)

    def test_hebrew_adjective_before_years(self):
        for text, years in {"ניסיון מוכח של כ- 5 שנים בתפקידים מערכתיים בפרויקטים מולטי דיסציפלינריים": 5,
                            "ניסיון מעשי של 3 שנים בפיתוח": 3, "ניסיון רלוונטי של שנתיים לפחות": 2}.items():
            self.assertEqual(extract_experience(text)[0], years, text)

    def test_graduate_alternative_path(self):
        text = "At least 3 years of hands-on backend experience, or a strong graduate with serious side projects."
        self.assertIsNone(extract_experience(text)[0])
        v = Classifier(load_config(None)).classify(J("Software Engineer – GCS Team", desc=text))
        self.assertTrue(v.accept, v.reject_reason)
        self.assertEqual(v.tier, "A")
        self.assertEqual(extract_experience("3+ years of Python or Go experience")[0], 3)

    def test_alternatively_path_does_not_raise_requirement(self):
        # abra "Application Security Engineer" (Dec 2026): degree + 2 years, or 3 years without a degree
        text = ("Education\nThe candidate must meet one of the following options:\n"
                "• Academic degree or Practical Engineering diploma with an emphasis on IT/Technology, plus at least "
                "2 years of experience in Information Security.\n"
                "• Professional course in Information Security, plus at least 2 years of experience in Information Security.\n"
                "• Alternatively, at least 3 years of professional experience in Information Security.")
        self.assertEqual(extract_experience(text)[0], 2)
        # an alternative path alone still counts
        self.assertEqual(extract_experience("BSc in CS.\nAlternatively, 4+ years of backend experience.")[0], 4)
        self.assertEqual(extract_experience("תואר במדעי המחשב ושנתיים ניסיון בפיתוח.\nלחילופין, 4 שנות ניסיון בפיתוח.")[0], 2)
        # the main path still rejects
        self.assertEqual(extract_experience("5+ years of Java experience.\nAlternatively, 8 years of experience.")[0], 5)

    def test_summary_prefers_role_section_and_skips_marketing(self):
        desc = ("Acme is a leading provider of cloud security.\nAbout the role:\nBuild detection pipelines in Python\n"
                "Own services end to end\nRequirements:\n- BSc in CS")
        self.assertEqual(extract_summary(desc), ["Build detection pipelines in Python", "Own services end to end"])
        plain = "Location: Tel Aviv\nWe are a leading company in fintech.\nYou will build backend services in Go for payments."
        self.assertEqual(extract_summary(plain), ["You will build backend services in Go for payments."])

    def test_requirements_section(self):
        desc = ("חברת X מגייסת DevOps\nמה אנחנו מחפשים?\n✔️ 2+ שנות ניסיון ב-AWS\n✔️ ניסיון ב-Kubernetes\n"
                "מעוניינים? שלחו קורות חיים!")
        self.assertEqual(extract_requirements(desc), ["2+ שנות ניסיון ב-AWS", "ניסיון ב-Kubernetes"])
        en = "About\nWe build.\nRequirements:\n- BSc in CS\n- 1+ years with Go\nBenefits:\n- Food"
        self.assertEqual(extract_requirements(en), ["BSc in CS", "1+ years with Go"])


class TestClassifier(unittest.TestCase):
    def setUp(self):
        self.c = Classifier(load_config(None))

    def test_graduates_welcome_to_apply_in_description(self):
        desc = ("EyeContact is looking for a Software Engineer to join our team full-time, on-site in Rehovot. "
                "Talented graduates and junior engineers are welcome to apply and help build a meaningful product.")
        v = self.c.classify(J("Software Engineer", loc="Rehovot, Center District, Israel", desc=desc))
        self.assertTrue(v.accept, v.reject_reason)
        self.assertEqual(v.tier, "A")

    def test_candidates_welcome_heading(self):
        desc = "Full-Time | On-Site | Netanya\nJunior & Early-Career Candidates Welcome\nAbout us"
        v = self.c.classify(J("Vibe Coder / AI Web Developer", desc=desc))
        self.assertTrue(v.accept, v.reject_reason)
        self.assertEqual(v.tier, "A")

    def test_linkedin_template_spam(self):
        cfg = load_config(None)
        cfg["match"]["include_unspecified_experience"] = True
        c = Classifier(cfg)
        spam = ("📢 NOW HIRING: SOFTWARE ENGINEER! 💻 Develop Smart Technologies.\n📍 Location: Israel 💰 Salary: ₪18,000–₪27,000 / Month\n"
                "Requirements: Bachelor's degree in Computer Science. Knowledge of Python, Java.")
        v = c.classify(J("Software Engineer", desc=spam))
        self.assertFalse(v.accept)
        self.assertTrue(v.reject_reason.startswith("spam template"), v.reject_reason)
        v = c.classify(J("Software Engineer", desc="We're hiring! Join our backend team.\nRequirements: BSc in Computer Science, Python."))
        self.assertTrue(v.accept, v.reject_reason)

    def test_experienced_intro_and_freelance(self):
        cfg = load_config(None)
        cfg["match"]["include_unspecified_experience"] = True
        c = Classifier(cfg)
        cv = ("CodeValue is looking for an experienced Cybersecurity Consultant to provide professional consulting.\n"
              "The engagement will be on a freelance basis.")
        v = c.classify(J("Cybersecurity Consultant", desc=cv))
        self.assertFalse(v.accept)
        v = c.classify(J("Security Analyst", desc="We are seeking an experienced analyst to join our SOC.\nRequirements:\n- 1 year SOC"))
        self.assertTrue(v.reject_reason.startswith("asks for experienced"), v.reject_reason)
        v = c.classify(J("Junior Security Analyst", desc="We are looking for an experienced mentor's apprentice"))
        self.assertTrue(v.accept, v.reject_reason)  # explicit junior title wins
        v = c.classify(J("Software Engineer (AI Training)", desc="This is a contract role, fully remote within Israel."))
        self.assertTrue(v.accept, v.reject_reason)

    def test_adjectives_before_experienced(self):
        cfg = load_config(None)
        cfg["match"]["include_unspecified_experience"] = True
        c = Classifier(cfg)
        v = c.classify(J("Software Development Engineer", desc="We are seeking a passionate and experienced Software Engineer to join the team."))
        self.assertTrue(v.reject_reason.startswith("asks for experienced"), v.reject_reason)
        for desc in ("We are looking for a junior and experienced engineers alike.",
                     "We are looking for a passionate and motivated engineer to work with experienced developers."):
            v = c.classify(J("Software Development Engineer", desc=desc))
            self.assertTrue(v.accept, v.reject_reason)

    def test_ui_engineer_is_frontend(self):
        c = Classifier(load_config(None))
        for title in ("Junior UI Engineer", "Junior UI Developer"):
            self.assertTrue(c.classify(J(title, desc="React and TypeScript")).accept, title)
        for title in ("Junior UI Designer", "Junior UI/UX Designer"):
            self.assertFalse(c.classify(J(title, desc="Figma")).accept, title)

    def test_cyops_analyst_is_security(self):
        c = Classifier(load_config(None))
        self.assertTrue(c.classify(J("Junior CyOps Analyst", desc="Investigate security alerts in our 24/7 SOC.")).accept)

    def test_hebrew_ai_implementer_titles(self):
        c = Classifier(load_config(None))
        d = "אנחנו מחפשים מיישם/ת AI עם ניסיון של כשנה בהקמה ובפיתוח של סוכנים ואוטומציות באמצעות כלי AI."
        for title in ("לארגון במרכז דרוש/ה מיישם/ת AI", "מיישם AI", "מיישמת AI"):
            v = c.classify(J(title, desc=d))
            self.assertTrue(v.accept, title)
            self.assertEqual(v.req_years, 1)
        for title in ("מיישם/ת SAP", "מיישם/ת Salesforce עם ידע ב AI", "מיישם/ת מערכות CRM"):
            self.assertFalse(c.classify(J(title, desc=d)).accept, title)

    def test_english_ai_implementer_titles(self):
        c = Classifier(load_config(None))
        d = "1+ years of hands-on experience building AI Agents and working with Microsoft Copilot - Must."
        for title in ("Junior AI Implementer", "AI Implementer"):
            v = c.classify(J(title, desc=d))
            self.assertTrue(v.accept, title)
            self.assertEqual(v.req_years, 1)
        for title in ("Senior AI Implementer", "PLM (Siemens Teamcenter) Implementer", "Salesforce Implementer"):
            self.assertFalse(c.classify(J(title, desc=d)).accept, title)

    def test_product_owner_experts_and_misspelled_architect_rejected(self):
        cfg = load_config(None)
        cfg["match"]["include_unspecified_experience"] = True
        c = Classifier(cfg)
        for title in ("Data Security Product Owner", "Cloud experts, Cloud security experts",
                      "ONE מגייסת אריכטקט אבטחת מידע וסייבר לחצי משרה בקרית אונו!", "ארכיטקט/ית אבטחת מידע"):
            self.assertFalse(c.classify(J(title, desc="Cloud security.")).accept, title)

    def test_youre_a_senior_engineer_rejected(self):
        cfg = load_config(None)
        cfg["match"]["include_unspecified_experience"] = True
        c = Classifier(cfg)
        d = "You’re a fit if\n* You’re a senior React and React Native engineer who has shipped both to production."
        v = c.classify(J("Full Stack Engineer", desc=d))
        self.assertFalse(v.accept)

    def test_platform_specific_titles_excluded(self):
        for t in ["Junior Salesforce Developer", "ERP developer", "Microsoft Copilot Studio Developer", "Cobol Developer",
                  "מפתח/ת Dynamics CRM", "SAP Implementation Specialist", "Founding Software Engineer"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)

    def test_senior_wording_without_years(self):
        desc = ("Requirements:\n- Strong application security expertise\n- A track record of owning research end-to-end\n"
                "- Threat modeling with OWASP")
        cfg = load_config(None)
        cfg["match"]["include_unspecified_experience"] = True
        v = Classifier(cfg).classify(J("Security Researcher", desc=desc))
        self.assertFalse(v.accept)
        self.assertTrue(v.reject_reason.startswith("senior wording"), v.reject_reason)
        v = Classifier(cfg).classify(J("Security Researcher", desc="Requirements:\n- Strong background in networking\n- Python"))
        self.assertTrue(v.accept, v.reject_reason)
        nisha = ("Core Qualifications\nDeep production experience with Java and Spring Boot.\n"
                 "Strong professional experience with React and TypeScript.\nBuild production-grade fullstack applications.")
        self.assertFalse(Classifier(cfg).classify(J("Full Stack Engineer", desc=nisha)).accept)

    def test_mentoring_juniors_is_not_an_entry_signal(self):
        v = self.c.classify(J("Software Engineer", desc="You will mentor junior engineers and own our backend."))
        self.assertFalse(v.accept)

    def test_junior_title(self):
        v = self.c.classify(J("Junior Backend Engineer"))
        self.assertTrue(v.accept)
        self.assertEqual(v.tier, "A")
        self.assertEqual(v.region, "israel")

    def test_senior_rejected(self):
        v = self.c.classify(J("Senior Backend Engineer", desc="1 year of experience"))
        self.assertFalse(v.accept)
        self.assertIn("seniority", v.reject_reason)

    def test_degree_named_graduate_title(self):
        desc = "מטריקס צפון מגייסת בוגרי/בוגרות תואר מדמ\"ח. פיתוח כלי בדיקות אוטומציה בשילוב AI. התפקיד כולל הכשרה."
        self.assertTrue(self.c.classify(J("Computer Science graduate", desc=desc)).accept)
        self.assertTrue(self.c.classify(J("בוגר/ת תואר מדמ\"ח", desc=desc)).accept)
        self.assertFalse(self.c.classify(J("Graduate Student", desc="Join our NLP research lab.")).accept)

    def test_generic_title_with_one_year(self):
        v = self.c.classify(J("Software Engineer", desc="Requirements:\n• 1+ years of experience in Python"))
        self.assertTrue(v.accept)
        self.assertEqual(v.tier, "B")

    def test_generic_title_two_years(self):
        v = self.c.classify(J("Security Engineer", desc="Requirements:\n• 2 years of experience in AppSec"))
        self.assertTrue(v.accept)
        self.assertEqual(v.tier, "C")

    def test_generic_title_three_years_rejected(self):
        v = self.c.classify(J("Backend Developer", desc="Requirements:\n• 3+ years of experience"))
        self.assertFalse(v.accept)
        self.assertIn("requires 3", v.reject_reason)

    def test_generic_title_no_signal_rejected_by_default(self):
        v = self.c.classify(J("Software Engineer", desc="Join our awesome team."))
        self.assertFalse(v.accept)
        self.assertEqual(v.reject_reason, "no experience signal")

    def test_unspecified_can_be_enabled(self):
        cfg = load_config(None)
        cfg["match"]["include_unspecified_experience"] = True
        v = Classifier(cfg).classify(J("Software Engineer", desc="Join our awesome team."))
        self.assertTrue(v.accept)
        self.assertTrue(v.warnings)

    def test_role_exclusions(self):
        for t in ["Junior Sales Development Rep", "Junior Product Manager", "Junior UX Designer",
                  "Junior Data Scientist", "Security Guard", "Manual QA Tester"]:
            self.assertFalse(self.c.classify(J(t)).accept, t)

    def test_physical_security_guards_excluded(self):
        # Nov 2026 👎: Brink's "Lobby Security", Team 3 "דרושה מאבטחת למוסד חינוכי"
        for t in ["Lobby Security", "דרושה מאבטחת למוסד חינוכי בכפר סבא", "מאבטח/ת לקניון", "Security Patrol Officer",
                  "Customer Service & Personal Security Agent (Multilingual)", "Customer Service Representative"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)
        for t in ["מיישם/ת הגנת סייבר ואבטחת מידע", "Junior Security Researcher", "SOC Analyst Tier 1"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)

    def test_experienced_and_expert_titles_are_senior(self):
        for t in ["Experienced Backend Engineer", "Expert Frontend Engineer"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)

    def test_nov_2026_review_titles(self):
        for t in ["System Engineer", "Information Security Consultant", "Network Security Engineer", "ממונה ביטחון אבטחת מידע",
                  "Quality Assurance Technologist", "GIS Training & Implementation Specialist", "AI Research Engineer - Chip Design",
                  "Freelance DevOps", "Full stack organic growth marketer", "Cyber Claims Executive",
                  "Full Stack Developer - Mid Level"]:
            self.assertFalse(self.c.classify(J(t, desc="Python, cloud and security work.")).accept, t)
        for t in ["Malware Analyst", "Junior Malware Researcher", "חוקר/ת נוזקות", "Detection Engineer", "מהנדס/ת Detection Engineering",
                  "Incident Responder", "Forensics Analyst", "CTI Analyst", "System Validation and Integration Engineer",
                  "Software Engineer (AI Training)", "Claims Automation Developer", "Junior - Mid Level Full Stack Developer"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)
        qa = "QA of medical devices under FDA and ISO 13485 regulations, CAPA and validation protocols."
        self.assertFalse(self.c.classify(J("Quality Assurance Engineer", desc=qa)).accept)
        # Hebrew QA title for a medical-device QMS role (MedDev Soft, Dec 2026); software QA in Hebrew still passes
        qms = ("Maintaining the ISO 13485 QMS for medical device manufacturers. "
               "Understanding of QMS fundamentals: document control, CAPA, internal audits. Junior level.")
        self.assertFalse(self.c.classify(J("ג'וניור/ית אבטחת איכות (QMS / ISMS)", desc=qms)).accept)
        self.assertTrue(self.c.classify(J("ג'וניור/ית אבטחת איכות תוכנה", desc="בדיקות תוכנה ואוטומציה ב-Python, Selenium ו-CI/CD.")).accept)

    def test_research_analyst_needs_a_security_description(self):
        sec = "Join our research group in an entry-level role to investigate emerging threats in cloud security."
        self.assertTrue(self.c.classify(J("Research Analyst", desc=sec)).accept)
        v = self.c.classify(J("Research Analyst", desc="Market research on consumer trends and pricing."))
        self.assertEqual(v.reject_reason, "title not in role families")

    def test_hebrew_and_ops_titles(self):
        for t in ["בודק/ת תוכנה DIGITAL", "איש/אשת SecOps", "AI FDE", "מפתח/ת תוכנה Full Stack ג'וניור"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)
        self.assertFalse(self.c.stage1(J("מפתח/ת הדרכה ולמידה דיגיטלית")).accept)
        # Matrix writes the typographic apostrophe
        self.assertEqual(_any(self.c.entry, "מפתח/ת JAVA ג’וניור לחברה פיננסית גדולה"), "ג’וניור")

    def test_sw_abbreviation(self):
        for t in ["Junior SW Engineer - Virtual Platforms", "SW Engineer - Enterprise Browser team"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)

    def test_adjacent_field_with_core_dev_role_passes(self):
        for t in ["Software developer and DevOps engineer", "iOS Developer", "React Native Developer"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)
        for t in ["Junior iOS Engineer", "Junior Data Scientist", "Sales Engineer"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)

    def test_integration_devops_and_qa_families(self):
        for t in ["Integration Specialist", "Integration Engineer", "AI Solutions & Implementation Specialist",
                  "API Integration Developer", "DevOps Engineer", "Cloud Engineer", "Junior QA Engineer",
                  "QA Automation Engineer", "Software Validation Engineer"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)

    def test_ai_role_titles(self):
        for t in ["AI Productivity Engineer", "AI Automation Developer", "LLM Agents Engineer", "GenAI Specialist",
                  "Junior Professional Services Engineer", "Deployment Engineer"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)
        for t in ["AI Sales Engineer", "AI Data Scientist", "Senior AI Engineer"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)

    def test_hardware_integrators_excluded(self):
        for t in ["System Integrator", "Network & Linux Integrator", "Field Engineering and Integration",
                  "אינטגרטור.ית בתחום האלקטרוניקה", "Embedded Integrator - Temporary", "Silicon Validation Engineer",
                  "PCIe System Integration Engineer", "SoC Clocks Design Automation Engineer",
                  "Signal Processing & AI Engineer"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)
        self.assertTrue(self.c.stage1(J("Junior SOC Analyst")).accept)
        for t in ["Junior Software Integrator", "SW Integrator", "Junior Release Integrator"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)
        for t in ["מומחה/ית תקשורת ואבטחת מידע", "Network Engineer"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)
        self.assertTrue(self.c.stage1(J("Network Security Researcher")).accept)

    def test_ai_builder_titles(self):
        for t in ["Junior AI Builder", "AI Builder", "AI Builder (Junior)"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)
        for t in ["Content and AI Builder", "AI Builder - Social Media Owner (Strategy + Execution)",
                  "Customer Enablement AI Builder", "AI Builder - Senior Software Engineer",
                  "Marketing AI Builder (Junior), Performance Marketing"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)

    def test_hardware_system_engineer_rejected(self):
        desc = "System engineering for naval electronic warfare suites: antenna arrays, RF receivers and airborne sensors."
        v = self.c.classify(J("System Engineer - Naval Systems", desc=desc))
        self.assertFalse(v.accept)  # a bare "System Engineer" title is no longer in the role families
        v = self.c.classify(J("System Integration Engineer", desc=desc))
        self.assertEqual((v.accept, v.reject_reason), (False, "hardware/electronics role"))
        self.assertFalse(self.c.stage1(J("Flight Test Engineer")).accept)

    def test_spare_parts_integration_is_hardware(self):
        desc = ("Build and qualify spare parts for the semiconductor industry. Work in a clean-room environment.\n"
                "Minimum Qualifications\n• Practical Engineer in Opto-Mechanical or Electrical fields.")
        v = self.c.classify(J("Spare Parts Integration Engineer", desc=desc))
        self.assertEqual((v.accept, v.reject_reason), (False, "hardware/electronics role"))

    def test_integration_with_hardware_text_rejected(self):
        desc = "Integrate electronic boards in the lab, work with oscilloscope and wiring harness, read schematics."
        v = self.c.classify(J("Integration Engineer", desc=desc))
        self.assertEqual((v.accept, v.reject_reason), (False, "hardware/electronics role"))
        v = self.c.classify(J("Junior Integration Engineer", desc="Build REST API integrations between our SaaS platform and customer CRMs."))
        self.assertTrue(v.accept, v.reject_reason)

    def test_pharma_production_qa_rejected(self):
        # Peer Pharm (Dec 2026): GMP quality of production batches, not software QA
        desc = ("Ensure compliance with GMP requirements, SOPs and work instructions.\n"
                "Review production documentation and batch records.\nPerform in-process quality checks and line clearance.")
        v = self.c.classify(J("Quality Assurance Specialist", desc=desc))
        self.assertEqual((v.accept, v.reject_reason), (False, "hardware/electronics role"))
        v = self.c.classify(J("Quality Assurance Specialist", desc="Test our web application with Playwright. 1 year of experience in QA."))
        self.assertTrue(v.accept, v.reject_reason)

    def test_dec_21_review(self):
        # Mertens (Dec 2026): networking + firewall administration under a "network & security" title
        for t in ["Network & Information Security Specialist (37971)", "Network and Cyber Security Specialist  (37081)",
                  "Network & Security Engineer"]:
            self.assertFalse(self.c.classify(J(t, desc="Check Point, Fortinet, VPN. 1 year of experience.")).accept, t)
        self.assertTrue(self.c.stage1(J("Network Security Researcher")).accept)
        # Stratasys "Testing Engineer-temp": physical test rigs
        desc = ("Define and execute test plans for subsystems and integrated systems.\n"
                "Design and build jigs and test benches to support testing and reliability experiments.\n"
                "Engineering or Practical Engineering degree.")
        v = self.c.classify(J("Testing Engineer-temp", desc=desc))
        self.assertEqual((v.accept, v.reject_reason), (False, "hardware/electronics role"))

    def test_frontend_included(self):
        for t in ["Junior Frontend Developer", "Angular Developer", "Junior React Engineer",
                  "Junior Full Stack Developer (Frontend focus)"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)

    def test_internship_included(self):
        v = self.c.classify(J("Security Research Intern"))
        self.assertTrue(v.accept)
        self.assertIn("internship", v.tags)

    def test_internship_for_current_students_only_rejected(self):
        for desc in ("Qualifications: Currently pursuing a Bachelor's degree in Computer Science, with an expected graduation in 2028.",
                     "This student position is structured as a one-and-a-half-year role, concluding upon completion of the academic degree.",
                     "דרישות: סטודנט/ית לתואר במדעי המחשב",
                     "Top Computer Sciences undergraduate student, with a GPA of 85 or higher and at least two years of studies remaining.",
                     "דרישות: סטודנט/ית למדעי המחשב, לפחות שנה וחצי לסיום התואר"):
            self.assertFalse(self.c.classify(J("Security Research Intern", desc=desc)).accept, desc)

    def test_crypto_ops_and_ai_tools_admin_excluded(self):
        # cryptocurrency operations and AI SaaS administration are not software/cyber roles
        for t in ["Crypto & Payments Officer", "AI Tools Operations Specialist", "AI Support Operations Specialist"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)
        for t in ["Cryptography Engineer", "Junior Crypto Engineer", "Artificial Intelligence Engineer",
                  "AI Solutions Specialist"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)

    def test_social_media_titles_excluded(self):
        for t in ["AI Automation & Social Media Specialist", "מנהל/ת סושיאל", "מומחה/ית רשתות חברתיות ו-AI"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)
        self.assertTrue(self.c.stage1(J("AI Automation Engineer")).accept)

    def test_internship_open_to_graduates_kept(self):
        for desc in ("Currently pursuing or recently completed a degree in Computer Science.",
                     "Current students and recent graduates are welcome."):
            self.assertTrue(self.c.classify(J("Software Engineer Intern", desc=desc)).accept, desc)

    def test_internal_staff_level_is_not_entry(self):
        v = self.c.classify(J("DevOps Engineer", desc="3+ years of experience in a DevOps role.", level="Internal Staff"))
        self.assertFalse(v.accept)
        self.assertEqual(v.reject_reason, "requires 3+ years")

    def test_student_parttime_excluded_by_default(self):
        self.assertFalse(self.c.classify(J("Backend Developer - Student Position")).accept)
        # open to graduates too
        self.assertTrue(self.c.classify(J("Software Developer (Full-time or Student, min. 50%)", loc="Tel Aviv",
                                          desc="Requirements: B.Sc in Computer Science, 0-1 years of experience")).accept)
        self.assertTrue(self.c.classify(J("Junior / Student Backend Developer", loc="Tel Aviv")).accept)

    def test_clearance_tag(self):
        v = self.c.classify(J("Junior Software Engineer", desc="Candidates must hold a security clearance"))
        self.assertTrue(v.accept)
        self.assertIn("clearance", v.tags)
        v = self.c.classify(J("מפתח/ת תוכנה בוגר/ת", loc="תל אביב", desc="נדרש סיווג ביטחוני"))
        self.assertIn("clearance", v.tags)

    def test_hebrew_title(self):
        v = self.c.classify(J("מפתח/ת Backend - בוגרי תואר", loc="פתח תקווה"))
        self.assertTrue(v.accept)

    def test_location_scope(self):
        self.assertFalse(self.c.classify(J("Junior Backend Engineer", loc="New York, NY")).accept)
        self.assertFalse(self.c.classify(J("Junior Backend Engineer", loc="Remote - US")).accept)
        v = self.c.classify(J("Junior Backend Engineer", loc="Remote (EMEA)"))
        self.assertTrue(v.accept)
        self.assertEqual(v.region, "remote")
        v = self.c.classify(J("Junior Backend Engineer", loc="Berlin, Germany", desc="Relocation support provided"))
        self.assertTrue(v.accept)
        self.assertEqual(v.region, "relocation")

    def test_title_junior_but_desc_requires_years_gets_warning(self):
        v = self.c.classify(J("Junior Backend Engineer", desc="Requirements:\n• 4 years of experience in backend"))
        self.assertTrue(v.accept)
        self.assertTrue(any("4" in w for w in v.warnings))

    def test_desc_entry_phrase(self):
        v = self.c.classify(J("Software Engineer", desc="No prior experience required. Fresh graduates welcome."))
        self.assertTrue(v.accept)
        self.assertEqual(v.tier, "A")

    def test_feedback_exclusions_oct_2026(self):
        for title in ["Lecturer in Software Engineering", "מרצה במחלקה להנדסת תוכנה", "Computer Numerical Control Programmer",
                      "Junior BI Developer - Position No. 1760", "Propulsion Systems Engineer"]:
            self.assertFalse(self.c.classify(J(title, desc="Junior, 1 year")).accept, title)
        job = Job(company_id="il", company="InfinityLabs R&D", job_id="1", title="Junior Software Engineer",
                  url="http://x", location="Tel Aviv, Israel", description="")
        self.assertEqual(self.c.classify(job).reject_reason.split(":")[0], "company excluded")

    def test_specialization_is_not_internship(self):
        # Log-On: "עם התמחות ב-OpenShift" means specialization, not an internship
        v = self.c.classify(J("איש/אשת DevOps עם התמחות ב-OpenShift", loc="תל אביב", desc="3 שנות ניסיון"))
        self.assertNotIn("internship", v.tags)
        self.assertFalse(v.accept)
        self.assertIn("internship", self.c.classify(J("משרת התמחות - מפתח/ת Backend", loc="תל אביב")).tags)

    def test_missed_role_titles_oct_28(self):
        for t in ["מהנדס/ת תוכנה RealTime + אפליקציות", "מהנדס תוכנה", "מהנדס.ת תוכנה", "Software Development Engineer",
                  "Offensive Researcher", "Software Quality Engineer", "Development Operations Engineer"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)
        self.assertEqual(self.c.stage1(J("מהנדס/ת תוכנה מנוסה")).reject_reason.split(":")[0], "seniority")

    def test_hebrew_qa_automation_title(self):
        self.assertTrue(self.c.stage1(J("בודק/ת אוטומציה")).accept)

    def test_review_nov_5(self):
        for t in ("Business Intelligence Developer Qlik Sense", "מפתח/ת BI", "Junior BI / ETL Developer",
                  "Clinical AI Specialist", "מומחה.ית סייבר בעולמות שרשרת האספקה", "מומחה/ית אבטחת מידע"):
            self.assertFalse(self.c.stage1(J(t)).accept, t)
        for t in ("Clinical Software Engineer", "מהנדס/ת אינטגרציית תוכנה ושילובים"):
            self.assertTrue(self.c.stage1(J(t)).accept, t)

    def test_forensic_accounting_excluded(self):
        self.assertFalse(self.c.stage1(J("מתמחה לתחום הביקורת החקירתית למחלקת ה- Forensics")).accept)
        self.assertFalse(self.c.stage1(J("Forensic Accounting Intern")).accept)
        self.assertTrue(self.c.stage1(J("Junior Digital Forensics Analyst")).accept)

    def test_teaching_and_it_roles_excluded(self):
        for title in ["מדריכ/ה סייבר לבני נוער", "Cyber Security Instructor", "IT Systems Engineer II",
                      "IT Support Specialist", "Help Desk Technician", "IT Systems & Infrastructure Engineer"]:
            self.assertFalse(self.c.classify(J(title, desc="Junior, 1 year")).accept, title)
        self.assertTrue(self.c.stage1(J("SOC / NOC Analyst")).accept)

    def test_coordinator_roles_excluded(self):
        for title in ["Cybersecurity Project Coordinator", "Quality Assurance Coordinator",
                      "Project Management | Business Processes & AI Implementation"]:
            self.assertFalse(self.c.stage1(J(title)).accept, title)

    def test_software_engineering_word_orders(self):
        for title in ["Software Engineering INTERN", "Software Engineering Intern - MetaDefender Cloud",
                      "Software/Firmware Engineering Intern", "Software Embedded Engineer", "Software Systems Engineer",
                      "Observability Engineer"]:
            self.assertTrue(self.c.stage1(J(title)).accept, title)
        self.assertFalse(self.c.stage1(J("Software Engineering Manager")).accept)

    def test_source_level_senior_rejected(self):
        v = self.c.classify(J("Software Engineer", level="Mid-Senior level", desc="1 year"))
        self.assertFalse(v.accept)

    def test_monitoring_engineer_decided_by_description(self):
        # Akita "Monitoring Engineer" (Dec 2026 miss): SIEM engineering, 1-2 years
        d = "Design and maintain SIEM solutions.\nAt least 1-2 years of hands-on experience in SIEM engineering or security monitoring"
        self.assertTrue(self.c.classify(J("Monitoring Engineer", desc=d)).accept)
        self.assertFalse(self.c.classify(J("Monitoring Engineer", desc="NOC shifts, network security and server uptime. 1 year of experience")).accept)
        self.assertFalse(self.c.stage1(J("Fraud Monitoring Analyst")).accept)

    def test_entry_level_embedded_engineer(self):
        # RAD "Embedded Engineer (Entry Level) #1363" (Dec 2026 miss): embedded software in C / C++ on Linux
        d = ("Develop embedded software in C and C++ for networking and communication systems.\nRequirements\n"
             "B.Sc. in Electronics Engineering, Electrical Engineering or Computer Engineering.\n"
             "0-4 years of software development experience in C/C++.")
        v = self.c.classify(J("Embedded Engineer (Entry Level) #1363", desc=d))
        self.assertTrue(v.accept)
        self.assertEqual(v.tier, "A")
        self.assertTrue(self.c.classify(J("Junior Embedded Engineer", desc=d)).accept)
        # electronics work, and titles without an entry-level word, stay out
        hw = "Design PCB schematics and debug boards with an oscilloscope. Python scripts for lab tests."
        self.assertFalse(self.c.classify(J("Junior Embedded Engineer", desc=hw)).accept)
        self.assertFalse(self.c.classify(J("Embedded Engineer", desc=d)).accept)
        self.assertFalse(self.c.classify(J("Senior Embedded Engineer", desc=d)).accept)

    def test_dec_28_review_rejections(self):
        for t in ["ראש/ת צוות SOC", "דרוש/ה ראש/ת תחום אבטחת איכות, בקרות וסיכונים", "ראש/ראשת צוות חוקרי סייבר", "ראש.ת צוות סייבר",
                  "מפתח/ת קובול AS400", "Cyber Security Risk Analyst 22412", "IT & Security Engineer (AI-Driven)",
                  "Contact Center Systems Analyst & Implementation Specialist (38255)"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)
        for t in ["חוקר/ת סייבר", "SOC Analyst", "Security Systems Analyst", "Cyber Security Analyst", "IT & Junior DevOps Engineer",
                  "Junior IT & AI Automation Developer", "מפתח/ת Full Stack"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)


if __name__ == "__main__":
    unittest.main()

class TestRemoteCountryAndYearsOf(unittest.TestCase):
    def setUp(self):
        self.c = Classifier(load_config(None))

    def test_plus_years_in_a_field(self):
        # Guardz "Support Operations & AI Automation Engineer" alerted as "no years stated"
        self.assertEqual(extract_experience("Requirements: 4+ years in support, escalation or software engineering.")[0], 4)
        self.assertIsNone(extract_experience("A stable company with 12+ years in business.")[0])

    def test_software_automation_titles(self):
        for t in ["Software Automation Engineer", "SW Automation Engineer"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)

    def test_bare_automation_engineer_decided_by_description(self):
        sw = "Build test frameworks in Python and Playwright for our SaaS platform. 1 year of experience in automation."
        for t in ["Automation Engineer", "Automation Engineer, CX (Playwright)", "Network Automation Engineer"]:
            self.assertTrue(self.c.classify(J(t, desc=sw)).accept, t)
        for d in ["Program PLC controllers on the factory floor.", "Python scripts for PLC and SCADA lines.", ""]:
            self.assertFalse(self.c.classify(J("Automation Engineer", desc=d)).accept, d)
        self.assertFalse(self.c.classify(J("Senior Automation Engineer", desc=sw)).accept)

    def test_hebrew_automation_engineer_decided_by_description(self):
        # Comblack "מהנדס/ת אוטומציה" (test automation, no years) was rejected as "title not in role families"
        sw = ("דרוש/ה מהנדס/ת אוטומציה לבדיקות לתעשייה ביטחונית.\nדרישות:\n▪ תואר רלוונטי / הסבה לאוטומציה\n"
              "▪ ניסיון של שנה לפחות בבדיקות\n▪ ניסיון ב־Python / C# / Java\n▪ היכרות עם REST API")
        for t in ["מהנדס/ת אוטומציה", "מהנדס אוטומציה", "מהנדסת אוטומציה"]:
            self.assertTrue(self.c.classify(J(t, desc=sw)).accept, t)
        self.assertFalse(self.c.classify(J("מהנדס/ת אוטומציה", desc="תכנות בקרים וקווי ייצור במפעל.")).accept)

    def test_junior_title_without_field_decided_by_description(self):
        sw = "Build backend microservices and APIs in Python for our cloud platform. Junior engineers welcome."
        for t in ["Junior-Mid Engineer", "Junior Engineer", "Graduate Engineer"]:
            self.assertTrue(self.c.classify(J(t, desc=sw)).accept, t)
        hw = "Design PCB boards, analog circuits and RF modules; lab work with oscilloscopes."
        for d in [hw, ""]:
            self.assertFalse(self.c.classify(J("Junior Engineer", desc=d)).accept, d)
        self.assertFalse(self.c.classify(J("Engineer", desc=sw)).accept)

    def test_graduate_exception_keeps_three_year_job(self):
        self.assertTrue(self.c.stage1(J("R&D Software Development")).accept)
        req = "3+ years of hands-on experience in C/C++ software development"
        v = self.c.classify(J("R&D Software Development", desc=req + " (exceptional recent graduates will also be considered)."))
        self.assertEqual((v.accept, v.tier), (True, "C"))
        self.assertFalse(self.c.classify(J("R&D Software Development", desc=req + ".")).accept)

    def test_app_dev_and_integration_validation_titles(self):
        for t in ["Applications Dev Engineer", "Application Development Engineer", "Integration & Validation Engineer 245443",
                  "Integration and Verification Engineer"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)
        v = self.c.classify(J("Applications Dev Engineer", desc="0-2+ years of experience with Java or a similar OO language."))
        self.assertTrue(v.accept)

    def test_cx_and_hw_titles_excluded(self):
        for t in ["CX Operations & AI Automation Specialist - Maternity leave cover", "Customer Experience AI Specialist",
                  "HW Test Engineer-1", "HW Integration Engineer"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)
        self.assertTrue(self.c.stage1(J("SW/HW Integration Engineer")).accept)

    def test_learning_content_developer_excluded(self):
        for t in ["מפתח/ת למידה", "מפתחת למידה", "Learning Experience Designer", "E-Learning Developer", "Instructional Designer"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)
        for t in ["Machine Learning Developer", "Junior Deep Learning Developer", "מפתח/ת תוכנה"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)

    def test_sqa_title_and_hebrew_cyber_risk_excluded(self):
        self.assertTrue(self.c.stage1(J("SQA Engineer")).accept)
        for t in ["איש/ת ניהול סיכוני סייבר ואבטחת מידע", "מנהל/ת סיכוני סייבר"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)
        self.assertTrue(self.c.stage1(J("מיישם/ת אבטחת מידע וסייבר")).accept)
        for t in ["דרוש/ה Cyber Risk Management Specialist לארגון מוביל", "Third Party Cyber Risk Specialist",
                  "Information Security Governance Specialist", "Third-Party Risk Analyst"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)
        self.assertTrue(self.c.stage1(J("Cyber Security Implementer")).accept)

    def test_programmer_hebrew_and_test_development_titles(self):
        for t in ["תוכניתן/ית ממשקים", "Test Development Engineer - Israel"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)

    def test_hebrew_software_test_engineer_titles(self):
        for t in ["(16122) מהנדס/ת בדיקות תוכנה", "(17048) מהנדס/ת בדיקות אוטומטיות", "מהנדסת בדיקות אוטומציה"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)
        # system/hardware test-and-integration engineers stay out
        for t in ["(16036) מהנדס/ת בדיקות ושילובים", "הנדסאי אלקטרוניקה - בדיקות חשמליות"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)

    def test_soc_chip_validation_excluded(self):
        self.assertFalse(self.c.stage1(J("SOC Functional Validation Engineer")).accept)
        for t in ["SOC Analyst", "SOC Automation Engineer", "Junior SOC Analyst Tier 1"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)

    def test_go_titles_and_vc_excluded(self):
        for t in ["Go Engineer", "Junior Go Developer", "GoLang Backend Developer"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)
        for t in ["Team8– AI-Native VC Associate, Cybersecurity & AI Infrastructure", "Venture Capital Analyst - Cyber"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)
        self.assertFalse(self.c.stage1(J("Go-To-Market Engineer")).accept)

    def test_cto_title_excluded_but_cto_office_passes(self):
        for t in ["CTO (Hands-on, Full-Stack) | Supply Chain Fintech | Israel", "Hands-on CTO - Full Stack"]:
            self.assertEqual(self.c.stage1(J(t)).reject_reason.split(":")[0], "seniority", t)
        for t in ["Full Stack Engineer - CTO Office", "Security Researcher- CTO Office", "CTO Office Software Engineer"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)

    def test_typescript_and_web_mobile_titles(self):
        for t in ["TypeScript Engineer, JS Agent", "JavaScript Engineer", "QA Engineer – Web & Mobile (5516)", "QA Engineer - Mobile & Web"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)
        for t in ["QA Engineer - Mobile", "Senior TypeScript Engineer"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)

    def test_years_followed_by_a_verb(self):
        self.assertEqual(extract_experience("Requirements\n5+ years shipping production software, owning work end to end")[0], 5)
        self.assertEqual(extract_experience("3-5 years writing Go")[0], 3)
        self.assertIsNone(extract_experience("20+ years serving customers worldwide")[0])

    def test_fronted_typo_title(self):
        self.assertTrue(self.c.stage1(J("Fronted Engineer – AI Datacenter Orchestration Platform")).accept)

    def test_misspelled_devops_titles(self):
        for t in ["Junior Devope Engineer", "Junior Dev Ops Engineer", "DevOp Engineer", "Junior DevOps Engineer"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)
        self.assertFalse(self.c.stage1(J("Junior Developmental Psychologist")).accept)

    def test_cyber_focus_titles(self):
        for t in ["Malware Analyst", "Malware Researcher", "AppSec Engineer", "App Sec Engineer", "Application Security Engineer",
                  "SOC Automation Engineer", "SOAR Engineer", "XSOAR Developer", "SOC Analyst T1", "Tier 1 SOC Analyst",
                  "SOC Analyst Tier 1/2", "SOC Analyst L1/L2", "בודק/ת חדירות", "Mobile Security Researcher",
                  "Android Vulnerability Researcher", "SOC Analyst Level 2 Clearance"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)
        for t in ["SOC Analyst Tier 2", "SOC Analyst T3", "SOC Analyst (L2/L3)", "Tier 2 SOC Analyst", "SOC Analyst Tier 2/3",
                  "Mobile Engineer"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)

    def test_plus_years_of_software_engineering(self):
        self.assertEqual(extract_experience("What you bring 4+ years of software engineering, with strong Python and Linux")[0], 4)

    def test_year_range_abbreviated_yrs_in(self):
        # CommIT Security Operations Engineer went out as "no years stated"
        txt = ("Must-haves (weights)\n• 15% — Security event investigation and alert triage (log correlation, "
               "timeline reconstruction); 3–5 yrs in security operations / security engineering / IT")
        self.assertEqual(extract_experience(txt)[0], 3)
        self.assertEqual(extract_experience("2-4 years in backend development")[0], 2)
        self.assertIsNone(extract_experience("We have grown 3-5 years in the market")[0])

    def test_remote_job_located_in_india_rejected(self):
        v = self.c.classify(J("SOC Analyst (Remote)", loc="Mumbai (Remote)", remote=True, desc="Entry-level SOC analyst"))
        self.assertFalse(v.accept)

    def test_remote_without_country_still_ok(self):
        from radar.filters import classify_location
        self.assertEqual(classify_location(J("Dev", loc="Remote", remote=True), load_config(None))[0], "remote")

    def test_remote_in_any_named_place_rejected(self):
        # Zscaler "Information Security Engineer": "Remote - Costa Rica" (no country list can name every place)
        from radar.filters import classify_location
        cfg = load_config(None)
        for loc in ["Remote - Costa Rica", "Remote, Cyprus", "Lisbon (Remote)", "Remote - Singapore"]:
            self.assertEqual(classify_location(J("Dev", loc=loc), cfg)[0], "", loc)
        for loc in ["Remote", "Remote (EMEA)", "Remote - Worldwide", "Fully Remote / Hybrid", "Remote, Israel", "Remote-first"]:
            self.assertNotEqual(classify_location(J("Dev", loc=loc), cfg)[0], "", loc)

    def test_hebrew_years_with_qualifier_before_experience(self):
        # UCL "מומחה/ית אינטגרציה": read as "no years stated"
        self.assertEqual(extract_experience("3 שנים ומעלה ניסיון בתפעול, אינטגרציה ותחזוקה של מערכות – חובה.")[0], 3)
        self.assertEqual(extract_experience("שנתיים ומעלה ניסיון עם Git ו-CI/CD – חובה.")[0], 2)
        self.assertEqual(extract_experience("4 שנים לפחות ניסיון בפיתוח")[0], 4)
        self.assertEqual(extract_experience("3 שנים ומעלה ניסיון ב-Java – יתרון")[0], None)

    def test_posting_that_says_coding_is_not_part_of_the_role(self):
        # iTalent "Application Development Engineer" (semiconductor applications)
        self.assertFalse(self.c.classify(J("Application Development Engineer", desc="1 year of experience with Python. Coding is not part of the role")).accept)
        self.assertTrue(self.c.classify(J("Application Development Engineer", desc="1 year of experience with Python. Coding is a big part of the role")).accept)

    def test_securities_lawyer_rejected(self):
        # IEC "Corporate & Securities Lawyer" went out because "secur" matches "Securities"
        for t in ["Corporate & Securities Lawyer", "Cyber & Privacy Attorney", "עורך/ת דין סייבר", "עורכ.ת דין סייבר", "עורכת דין אבטחת מידע"]:
            self.assertTrue(self.c.stage1(J(t)).reject_reason.startswith("role excluded"), t)
        self.assertTrue(self.c.stage1(J("Security Engineer")).accept)

    def test_product_manager_ad_under_another_title(self):
        # Nisha "AI Evaluation Specialist": the text hires a product manager
        self.assertFalse(self.c.classify(J("AI Evaluation Specialist", desc="Requirements:\n2+ years of product management experience")).accept)
        self.assertTrue(self.c.classify(J("AI Evaluation Specialist", desc="Requirements:\n2+ years of Python experience, working with product management")).accept)

    def test_years_as_a_role(self):
        # "Security Architecture Team Leader" went out as "no years stated"
        self.assertEqual(extract_experience("• 1+ years as a TL and at least 5 years as security architect.")[0], 5)
        self.assertEqual(extract_experience("3 years as a backend developer")[0], 3)
        self.assertIsNone(extract_experience("Celebrating 10 years as a leading vendor")[0])
        self.assertIsNone(extract_experience("2 years as a QA engineer is an advantage")[0])

    def test_team_leader_title_is_senior(self):
        self.assertTrue(self.c.stage1(J("Security Architecture Team Leader")).reject_reason.startswith("seniority"))

    def test_physical_security_rejected(self):
        # Pinkerton "Regional Security Advisor"
        self.assertFalse(self.c.stage1(J("Regional Security Advisor")).accept)
        self.assertFalse(self.c.classify(J("Security Specialist", desc="Primary point of contact for all physical security issues")).accept)
        self.assertTrue(self.c.classify(J("Security Analyst", desc="SOC analyst, 1 year of experience. Data centers have physical security")).accept)

    def test_physical_gsoc_operators_excluded(self):
        # MAX Security, Dec 2026: protection services, not a cyber SOC
        for t in ["Global Security Operations Center (GSOC) Operator", "GSOC Operator", "Global Security Operations Center Operator"]:
            self.assertFalse(self.c.stage1(J(t)).accept, t)
        for t in ["Security Operations Center Analyst", "SOC Operator", "GSOC Cyber Analyst"]:
            self.assertTrue(self.c.stage1(J(t)).accept, t)

    def test_systems_analyst_ad_under_another_title(self):
        # Blue-Premium "Software Engineer": the text hires a Siebel CRM systems analyst
        self.assertFalse(self.c.classify(J("Software Engineer", desc="דרוש/ה מנתח/ת מערכות CRM / Siebel שרוצה להשפיע")).accept)
        self.assertTrue(self.c.classify(J("Software Engineer", desc="דרוש/ה מנתח/ת מערכות ומפתח/ת Python, שנת ניסיון")).accept)
        self.assertTrue(self.c.classify(J("Software Engineer", desc="עבודה מול מנתחי מערכות, שנת ניסיון בפיתוח")).accept)

    def test_title_that_is_only_development(self):
        # FAZE Security "Development": a software developer on an offensive-security platform
        self.assertTrue(self.c.classify(J("Development", desc="Strong software development and programming skills. 1 year of experience")).accept)
        self.assertFalse(self.c.classify(J("Development", desc="Raise donations and grow partnerships for the museum")).accept)
        self.assertFalse(self.c.stage1(J("Business Development")).accept)

    def test_years_managing(self):
        # Comblack "Network and Information Security" 👎 went out as "no years stated"
        self.assertEqual(extract_experience("5+ years managing and configuring switches and routers (Cisco advantage) – Mandatory.")[0], 5)
        self.assertIsNone(extract_experience("3+ years managing cloud environments is an advantage")[0])
        for title in ["Network and Information Security - 26488", "Network & Cyber Security"]:
            self.assertFalse(self.c.stage1(J(title)).accept, title)
        for title in ["Network Security Researcher", "Software Developer, Network and Information Security"]:
            self.assertTrue(self.c.stage1(J(title)).accept, title)

    def test_years_without_the_word_years(self):
        # Millennium "Full-Stack AI Engineer" 👎 went out as "no years stated"
        d = "5+ Software engineering experience building and supporting scalable, data-intensive applications"
        self.assertEqual(extract_experience(d)[0], 5)
        self.assertFalse(self.c.classify(J("Full-Stack AI Engineer", desc=d)).accept)
        self.assertEqual(extract_experience("2+ hands-on experience with Python")[0], 2)
        self.assertIsNone(extract_experience("5+ backend experience is an advantage")[0])
        for text in ["Experience with Angular 15+", "Work with 10+ teams, experience with Git", "40+ industry experience"]:
            self.assertIsNone(extract_experience(text)[0], text)

    def test_posting_that_calls_itself_senior(self):
        # Chargeflow "Software Engineer (AI-Native)"
        self.assertFalse(self.c.classify(J("Software Engineer", desc="This is a very senior, hands-on individual contributor opportunity.")).accept)
        self.assertTrue(self.c.classify(J("Software Engineer", desc="This is a role where you work with senior engineers. 1 year of experience")).accept)

    def test_hebrew_pharma_quality_assurance_rejected(self):
        # Nisha "QA Specialist": EU-GMP product quality
        d = "ניסיון של לפחות שנתיים באיכות בתעשיות פרמצבטיות, מכשור רפואי - חובה\nהיכרות עם תקני איכות: EU-GMP"
        self.assertFalse(self.c.classify(J("אחראי.ת אבטחת איכות/ QA Specialist", desc=d)).accept)
        self.assertTrue(self.c.classify(J("QA Engineer", desc="בדיקות תוכנה למכשור רפואי, שנת ניסיון")).accept)
