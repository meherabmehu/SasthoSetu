"""Hand-written clinical vignettes for scoring the smart interview.

Each vignette is a textbook presentation of one condition, written from
standard clinical teaching and not from the knowledge base's multipliers. It
says who the patient is (age, sex, measured temperature, days ill), what they
type (Bangla, Banglish or English), which symptoms they really have, and how
they would answer the history questions.

The evaluator answers every question the interview asks from the vignette:

* a symptom question is "yes" when the symptom is in ``has``, else "no";
* a history question uses ``answers``, else "unknown";
* the danger checks are "no" unless ``answers`` says otherwise;
* age, sex and days come from the vignette; a woman is not pregnant unless
  ``answers`` says so.

These are synthetic teaching cases with no patient data. They must be reviewed
by a clinician before the results are used to make any clinical claim.
"""
from __future__ import annotations


def V(condition, age, sex, temperature_c, days, note, has="", answers=None, emergency=False):
    return {
        "condition": condition, "age": age, "sex": sex, "temperature_c": temperature_c,
        "days": days, "note": note, "has": set(has.split()), "answers": answers or {},
        "expect_emergency": emergency,
    }


VIGNETTES = [
    # --- Appendicitis: pain moving to the lower right, constant, vomiting, low fever.
    V("appendicitis", 19, "male", 38.1, 1, "pet betha, bomi bomi lagche",
      "abdominal_pain vomiting fever",
      {"hx:abdomen:site": "lower_right", "hx:abdomen:pattern": "constant", "severity": "severe", "course": "worse"}),
    V("appendicitis", 24, "female", 37.9, 1, "nabhir kache betha chilo ekhon dan dike niche, bomi hoyeche",
      "abdominal_pain vomiting fever",
      {"hx:abdomen:site": "lower_right", "hx:abdomen:pattern": "constant", "course": "worse"}),
    V("appendicitis", 12, "male", 38.3, 1, "পেটে ব্যথা আর বমি",
      "abdominal_pain vomiting fever",
      {"hx:abdomen:site": "lower_right", "hx:abdomen:pattern": "constant", "severity": "severe"}),
    V("appendicitis", 30, "male", None, 2, "lower right belly pain since yesterday",
      "abdominal_pain vomiting",
      {"hx:abdomen:site": "lower_right", "hx:abdomen:pattern": "constant", "course": "worse"}),
    V("appendicitis", 16, "female", 38.0, 1, "pete khub betha, jor jor lagche",
      "abdominal_pain fever vomiting",
      {"hx:abdomen:site": "lower_right", "hx:abdomen:pattern": "constant"}),

    # --- Typhoid: a week or more of steady fever, headache, belly discomfort, weakness.
    V("typhoid", 22, "male", 39.0, 8, "jor ar matha betha, ek shoptaho dhore",
      "fever high_fever headache weakness abdominal_pain",
      {"hx:fever:pattern": "constant", "hx:fever:chills": "no", "hx:abdomen:site": "all_over"}),
    V("typhoid", 9, "female", 39.2, 7, "৭ দিন ধরে জ্বর, পেটে ব্যথা",
      "fever high_fever abdominal_pain headache weakness",
      {"hx:fever:pattern": "constant", "hx:abdomen:site": "all_over", "hx:gut:shared_food": "no"}),
    V("typhoid", 28, "female", 38.8, 10, "fever for 10 days, weak, headache",
      "fever headache weakness fatigue",
      {"hx:fever:pattern": "constant", "hx:fever:chills": "no"}),
    V("typhoid", 18, "male", 39.4, 6, "jor kombe na, pet kharap, patla paykhana",
      "fever high_fever diarrhea abdominal_pain weakness",
      {"hx:fever:pattern": "constant", "hx:gut:frequency": "under_3"}),
    V("typhoid", 35, "male", 38.9, 9, "jor ar shorir durbol",
      "fever weakness headache fatigue",
      {"hx:fever:pattern": "constant", "hx:fever:chills": "no", "course": "same"}),

    # --- Dengue: sudden high fever 2-4 days, pain behind the eyes, body ache, rash.
    V("dengue", 25, "male", 39.8, 2, "khub jor, chokhe betha, gaye betha",
      "fever high_fever eye_pain body_ache headache",
      {"hx:fever:pattern": "constant", "hx:fever:chills": "no"}),
    V("dengue", 31, "female", 40.0, 3, "high fever, body ache and rash",
      "fever high_fever body_ache rash headache",
      {"hx:fever:chills": "no"}),
    V("dengue", 14, "male", 39.5, 2, "জ্বর, মাথা ব্যথা, চোখে ব্যথা",
      "fever high_fever headache eye_pain body_ache",
      {"hx:fever:pattern": "constant"}),
    V("dengue", 40, "male", 39.6, 3, "jor, matha betha, shorir betha",
      "fever high_fever headache body_ache eye_pain",
      {"hx:fever:chills": "no"}),
    V("dengue", 22, "female", 39.9, 2, "onek jor, gaye lal dag",
      "fever high_fever rash body_ache headache",
      {"hx:fever:chills": "no"}),

    # --- Malaria: fever with shaking chills that comes and goes, sweats, headache.
    V("malaria", 27, "male", 39.2, 4, "kapuni diye jor ashe",
      "fever high_fever headache body_ache night_sweats",
      {"hx:fever:chills": "yes", "hx:fever:pattern": "comes_and_goes"}),
    V("malaria", 35, "male", 38.9, 5, "fever with chills, comes and goes",
      "fever headache body_ache",
      {"hx:fever:chills": "yes", "hx:fever:pattern": "comes_and_goes"}),
    V("malaria", 10, "female", 39.4, 3, "কাঁপুনি দিয়ে জ্বর, বমি",
      "fever high_fever vomiting headache",
      {"hx:fever:chills": "yes", "hx:fever:pattern": "comes_and_goes"}),
    V("malaria", 45, "male", 39.0, 6, "jor ashe jay, ghame bhije jai",
      "fever night_sweats headache weakness",
      {"hx:fever:chills": "yes", "hx:fever:pattern": "comes_and_goes"}),
    V("malaria", 30, "female", 39.6, 4, "jor ar matha betha, kapuni",
      "fever high_fever headache body_ache",
      {"hx:fever:chills": "yes", "hx:fever:pattern": "comes_and_goes"}),

    # --- Chikungunya: fever with severe joint pain, often a rash.
    V("chikungunya", 38, "female", 39.1, 2, "jor ar giteh giteh betha",
      "fever joint_pain body_ache headache",
      {"hx:fever:chills": "no"}),
    V("chikungunya", 45, "male", 38.8, 3, "fever and severe joint pain",
      "fever joint_pain rash",
      {"hx:fever:chills": "no"}),
    V("chikungunya", 29, "female", 39.0, 2, "জ্বর, গিরায় গিরায় ব্যথা",
      "fever joint_pain body_ache rash",
      {}),
    V("chikungunya", 55, "male", 38.6, 4, "jor, hat payer gite betha",
      "fever joint_pain headache",
      {}),

    # --- Influenza: sudden fever with cough, sore throat, aches, a few days.
    V("influenza", 26, "male", 38.7, 2, "jor, kashi, gola betha",
      "fever cough sore_throat body_ache headache",
      {"hx:cough:sputum": "dry", "hx:throat:white_patches": "no"}),
    V("influenza", 33, "female", 38.9, 2, "fever, cough and body ache",
      "fever cough body_ache headache runny_nose",
      {"hx:cough:sputum": "dry"}),
    V("influenza", 20, "male", 39.0, 1, "জ্বর আর কাশি, গা ব্যথা",
      "fever cough body_ache sore_throat",
      {"hx:cough:sputum": "dry"}),
    V("influenza", 40, "female", 38.5, 3, "jor, sordi, kashi",
      "fever cough runny_nose sore_throat body_ache",
      {"hx:cough:sputum": "dry"}),
    V("influenza", 15, "female", 38.8, 2, "fever and sore throat with cough",
      "fever cough sore_throat runny_nose body_ache",
      {"hx:cough:sputum": "dry", "hx:throat:white_patches": "no"}),

    # --- Common cold: runny nose, sore throat, mild cough, no real fever.
    V("common_cold", 25, "male", 37.0, 2, "runny nose and sneezing",
      "runny_nose sore_throat cough", {"hx:cough:sputum": "dry"}),
    V("common_cold", 8, "female", None, 2, "সর্দি আর হালকা কাশি",
      "runny_nose cough", {"hx:cough:sputum": "dry"}),
    V("common_cold", 34, "female", 37.2, 3, "runny nose and sore throat",
      "runny_nose sore_throat", {"hx:throat:white_patches": "no"}),
    V("common_cold", 50, "male", None, 2, "সর্দি আর গলা ব্যথা",
      "runny_nose sore_throat cough", {"hx:cough:sputum": "dry"}),

    # --- Pneumonia (no breathlessness yet): fever, productive cough, sharp chest pain.
    V("pneumonia", 68, "male", 38.9, 3, "kashi ar jor, kof ashe",
      "cough fever chest_pain weakness",
      {"hx:cough:sputum": "phlegm", "hx:chest:character": "sharp", "hx:fever:chills": "yes"}),
    V("pneumonia", 72, "female", 38.6, 4, "কাশি, জ্বর, কফ",
      "cough fever weakness",
      {"hx:cough:sputum": "phlegm", "hx:fever:chills": "yes", "course": "worse"}),
    V("pneumonia", 35, "male", 39.2, 3, "fever, cough with phlegm, chest hurts when I breathe",
      "cough fever high_fever chest_pain",
      {"hx:cough:sputum": "phlegm", "hx:chest:character": "sharp", "hx:chest:site": "right"}),
    V("pneumonia", 4, "male", 39.0, 2, "bacchar kashi ar jor",
      "cough fever high_fever",
      {"hx:cough:sputum": "phlegm", "course": "worse"}),
    V("pneumonia", 60, "male", 38.7, 5, "jor, kashi, buke betha",
      "cough fever chest_pain weakness",
      {"hx:cough:sputum": "phlegm", "hx:chest:character": "sharp", "hx:fever:chills": "yes"}),

    # --- Tuberculosis: cough for weeks, weight loss, night sweats, evening fever.
    V("tuberculosis", 40, "male", 37.8, 30, "ek mash dhore kashi",
      "cough weight_loss night_sweats fever fatigue",
      {"hx:cough:sputum": "phlegm"}),
    V("tuberculosis", 32, "female", None, 21, "তিন সপ্তাহ ধরে কাশি, ওজন কমছে",
      "cough weight_loss night_sweats fatigue",
      {"hx:cough:sputum": "phlegm"}),
    V("tuberculosis", 55, "male", 37.9, 45, "cough for 6 weeks, losing weight",
      "cough weight_loss night_sweats fever weakness",
      {"hx:cough:sputum": "blood"}),
    V("tuberculosis", 25, "male", None, 20, "kashi kombe na, rate ghame",
      "cough night_sweats weight_loss fatigue",
      {"hx:cough:sputum": "phlegm"}),
    V("tuberculosis", 60, "female", 37.6, 60, "dui mash kashi, jor jor bhab",
      "cough fever weight_loss weakness",
      {"hx:cough:sputum": "phlegm"}),

    # --- Acute gastroenteritis: diarrhoea and vomiting, cramps, often shared food.
    V("acute_gastroenteritis", 28, "male", 37.8, 1, "patla paykhana ar bomi",
      "diarrhea vomiting abdominal_pain",
      {"hx:gut:frequency": "3_to_5", "hx:gut:shared_food": "yes", "hx:abdomen:pattern": "cramping"}),
    V("acute_gastroenteritis", 6, "female", 38.0, 1, "পাতলা পায়খানা, বমি, পেট মোচড়ায়",
      "diarrhea vomiting abdominal_pain fever",
      {"hx:gut:frequency": "3_to_5", "hx:abdomen:pattern": "cramping"}),
    V("acute_gastroenteritis", 35, "female", None, 1, "diarrhea and stomach cramps after a wedding meal",
      "diarrhea abdominal_pain vomiting",
      {"hx:gut:frequency": "3_to_5", "hx:gut:shared_food": "yes", "hx:abdomen:pattern": "cramping"}),
    V("acute_gastroenteritis", 22, "male", 38.2, 2, "pet kharap, patla paykhana, jor",
      "diarrhea fever abdominal_pain",
      {"hx:gut:frequency": "3_to_5", "hx:abdomen:pattern": "cramping"}),
    V("acute_gastroenteritis", 45, "male", None, 1, "bomi ar patla paykhana",
      "vomiting diarrhea abdominal_pain",
      {"hx:gut:frequency": "under_3", "hx:gut:shared_food": "yes"}),

    # --- Cholera: profuse watery diarrhoea, vomiting, weakness, no fever.
    V("cholera", 30, "male", 36.8, 1, "chaler panir moto patla paykhana, onekbar",
      "diarrhea vomiting weakness",
      {"hx:gut:frequency": "6_plus", "hx:gut:shared_food": "no", "hx:abdomen:pattern": "comes_and_goes"}),
    V("cholera", 25, "female", None, 1, "অনেকবার পাতলা পায়খানা আর বমি",
      "diarrhea vomiting weakness dizziness",
      {"hx:gut:frequency": "6_plus"}),
    V("cholera", 40, "male", 37.0, 1, "watery diarrhea many times, very weak",
      "diarrhea weakness vomiting",
      {"hx:gut:frequency": "6_plus"}),
    V("cholera", 18, "male", None, 1, "bar bar patla paykhana",
      "diarrhea vomiting weakness",
      {"hx:gut:frequency": "6_plus"}),

    # --- Peptic ulcer: upper burning pain for weeks, heartburn, related to meals.
    V("peptic_ulcer", 42, "male", None, 30, "acidity ar pet betha",
      "abdominal_pain heartburn",
      {"hx:abdomen:site": "upper", "hx:abdomen:pattern": "comes_and_goes"}),
    V("peptic_ulcer", 35, "female", None, 20, "বুক জ্বালাপোড়া, পেটে ব্যথা",
      "abdominal_pain heartburn",
      {"hx:abdomen:site": "upper", "hx:abdomen:pattern": "comes_and_goes"}),
    V("peptic_ulcer", 50, "male", None, 60, "upper stomach pain and acidity for two months",
      "abdominal_pain heartburn vomiting",
      {"hx:abdomen:site": "upper", "hx:abdomen:pattern": "comes_and_goes"}),
    V("peptic_ulcer", 28, "male", None, 14, "gastric pain, khali pete beshi",
      "abdominal_pain heartburn",
      {"hx:abdomen:site": "upper", "hx:abdomen:pattern": "comes_and_goes"}),
    V("peptic_ulcer", 60, "female", None, 40, "pet betha upor dike, tok dheku",
      "abdominal_pain heartburn",
      {"hx:abdomen:site": "upper"}),

    # --- Hepatitis: jaundice, tiredness, poor appetite, upper right discomfort.
    V("hepatitis", 24, "male", 37.8, 7, "chokh holud, prosrab holud",
      "jaundice fatigue abdominal_pain vomiting",
      {"hx:abdomen:site": "upper"}),
    V("hepatitis", 30, "female", None, 10, "জন্ডিস, খেতে ইচ্ছা করে না",
      "jaundice fatigue vomiting",
      {}),
    V("hepatitis", 19, "male", 38.0, 5, "yellow eyes, tired, mild fever",
      "jaundice fatigue fever",
      {}),
    V("hepatitis", 40, "male", None, 14, "jaundice hoyeche, weakness",
      "jaundice fatigue weakness abdominal_pain",
      {"hx:abdomen:site": "upper"}),

    # --- Urinary tract infection: burning, frequency, lower belly ache, mostly women.
    V("urinary_tract_infection", 28, "female", None, 2, "prosrabe jala",
      "burning_urination frequent_urination abdominal_pain",
      {"hx:urine:flank": "no", "hx:abdomen:site": "lower_middle"}),
    V("urinary_tract_infection", 35, "female", 37.6, 3, "প্রস্রাবে জ্বালা, বারবার প্রস্রাব",
      "burning_urination frequent_urination",
      {"hx:urine:flank": "no"}),
    V("urinary_tract_infection", 45, "female", None, 2, "burning urination",
      "burning_urination frequent_urination blood_in_urine",
      {"hx:urine:flank": "no"}),
    V("urinary_tract_infection", 22, "female", 38.4, 3, "prosrabe jala ar jor",
      "burning_urination fever frequent_urination",
      {"hx:urine:flank": "yes"}),
    V("urinary_tract_infection", 65, "male", None, 4, "prosrabe jala kore, frequent urination",
      "burning_urination frequent_urination",
      {"hx:urine:flank": "no"}),

    # --- Diabetes: thirst, passing urine often, weight loss, tiredness, weeks.
    V("diabetes", 48, "male", None, 30, "always thirsty and frequent urination",
      "excessive_thirst frequent_urination fatigue weight_loss", {}),
    V("diabetes", 55, "female", None, 60, "অনেক পিপাসা, ওজন কমছে",
      "excessive_thirst weight_loss frequent_urination fatigue", {}),
    V("diabetes", 40, "male", None, 45, "always thirsty and urinating a lot",
      "excessive_thirst frequent_urination blurred_vision", {}),
    V("diabetes", 60, "male", None, 90, "খুব পিপাসা লাগে, দুর্বল লাগছে",
      "excessive_thirst fatigue weakness frequent_urination weight_loss", {}),

    # --- Kidney disease: swollen legs or face, tiredness, high blood pressure.
    V("kidney_disease", 58, "male", None, 30, "pa fule geche, shorir durbol",
      "swelling_legs fatigue weakness high_bp", {}),
    V("kidney_disease", 50, "female", None, 20, "পা ফুলে গেছে, শরীর ফুলে যাচ্ছে",
      "swelling swelling_legs fatigue", {}),
    V("kidney_disease", 65, "male", None, 60, "swollen legs and high blood pressure",
      "swelling_legs high_bp fatigue", {}),
    V("kidney_disease", 45, "male", None, 14, "প্রস্রাবে রক্ত, পা ফুলে গেছে",
      "blood_in_urine swelling_legs high_bp", {"symptom:burning_urination": "no"}),

    # --- Possible pregnancy: missed period, morning sickness, tiredness.
    V("possible_pregnancy", 24, "female", None, 10, "mashik bondho, bomi bomi bhab",
      "missed_period vomiting fatigue", {"pregnant": "unknown"}),
    V("possible_pregnancy", 27, "female", None, 14, "পিরিয়ড মিস হয়েছে, বমি লাগে",
      "missed_period vomiting", {"pregnant": "unknown"}),
    V("possible_pregnancy", 30, "female", None, 7, "missed period and morning vomiting",
      "missed_period vomiting fatigue", {"pregnant": "unknown"}),
    V("possible_pregnancy", 21, "female", None, 20, "mashik bondho, always tired",
      "missed_period fatigue", {"pregnant": "unknown"}),

    # --- Arthritis: joint pain and swelling for months, older adults.
    V("arthritis", 62, "female", None, 90, "hatu betha, fule geche",
      "joint_pain swelling", {"hx:msk:injury": "no", "symptom:swelling": "yes"}),
    V("arthritis", 55, "male", None, 60, "গিরায় ব্যথা আর ফোলা",
      "joint_pain swelling", {"hx:msk:injury": "no"}),
    V("arthritis", 70, "female", None, 180, "knee pain for months",
      "joint_pain", {"hx:msk:injury": "no", "hx:msk:night": "no"}),
    V("arthritis", 48, "female", None, 120, "joint pain onek din dhore",
      "joint_pain swelling body_ache", {"hx:msk:injury": "no"}),

    # --- Mechanical back pain: after lifting, no leg weakness.
    V("mechanical_back_pain", 35, "male", None, 3, "komor betha, bhari jinish tule",
      "back_pain", {"hx:msk:injury": "yes", "hx:msk:numbness": "no", "hx:msk:night": "no"}),
    V("mechanical_back_pain", 42, "female", None, 5, "কোমরে ব্যথা",
      "back_pain", {"hx:msk:injury": "no", "hx:msk:night": "no"}),
    V("mechanical_back_pain", 28, "male", None, 2, "lower back pain after lifting",
      "back_pain", {"hx:msk:injury": "yes", "hx:msk:radiation": "no"}),
    V("mechanical_back_pain", 50, "male", None, 7, "pith betha, nichu hole beshi",
      "back_pain", {"hx:msk:injury": "no", "hx:msk:radiation": "yes"}),

    # --- Migraine: one-sided throbbing headache, vomiting, light hurts, recurrent.
    V("migraine", 26, "female", None, 1, "matha ek pashe betha, bomi",
      "headache vomiting",
      {"hx:headache:site": "one_side", "hx:headache:character": "throbbing", "severity": "severe"}),
    V("migraine", 32, "female", None, 1, "মাথা ব্যথা, এক পাশে দপদপ",
      "headache vomiting blurred_vision",
      {"hx:headache:site": "one_side", "hx:headache:character": "throbbing"}),
    V("migraine", 22, "male", None, 1, "throbbing headache on one side with nausea",
      "headache vomiting",
      {"hx:headache:site": "one_side", "hx:headache:character": "throbbing"}),
    V("migraine", 40, "female", None, 2, "adha matha betha, alo te kosto",
      "headache vomiting blurred_vision",
      {"hx:headache:site": "one_side", "hx:headache:character": "throbbing"}),
    V("migraine", 17, "female", None, 1, "matha betha, bomi bomi",
      "headache vomiting",
      {"hx:headache:site": "one_side", "hx:headache:character": "throbbing"}),

    # --- Tension headache: both sides, pressing band, stress, poor sleep.
    V("tension_headache", 35, "male", None, 3, "matha betha ar insomnia",
      "headache anxiety insomnia",
      {"hx:headache:site": "both_sides", "hx:headache:character": "pressing", "severity": "mild"}),
    V("tension_headache", 28, "female", None, 5, "মাথা ব্যথা, দুই পাশে চাপ",
      "headache insomnia fatigue",
      {"hx:headache:site": "both_sides", "hx:headache:character": "pressing"}),
    V("tension_headache", 45, "male", None, 7, "pressing headache like a tight band",
      "headache fatigue",
      {"hx:headache:site": "forehead", "hx:headache:character": "pressing", "severity": "mild"}),
    V("tension_headache", 30, "female", None, 4, "matha betha, kaj er chap",
      "headache anxiety",
      {"hx:headache:site": "both_sides", "hx:headache:character": "pressing"}),

    # --- Hypertensive urgency: known high pressure, headache, no stroke signs.
    V("hypertensive_urgency", 58, "male", None, 1, "pressure beshi, matha betha",
      "high_bp headache dizziness", {"hx:headache:site": "back_of_head"}),
    V("hypertensive_urgency", 62, "female", None, 2, "প্রেসার বেড়ে গেছে, মাথা ঘোরে",
      "high_bp dizziness headache", {}),
    V("hypertensive_urgency", 50, "male", None, 1, "high blood pressure and headache",
      "high_bp headache", {"hx:headache:site": "back_of_head"}),

    # --- Anxiety: palpitations, worry, poor sleep, no chest pain.
    V("anxiety_disorder", 26, "female", None, 30, "বুক ধড়ফড় করছে, অস্থির লাগে",
      "palpitations anxiety insomnia", {}),
    V("anxiety_disorder", 32, "male", None, 20, "খুব দুশ্চিন্তা হয়, রাতে ঘুম আসে না",
      "anxiety insomnia fatigue", {}),
    V("anxiety_disorder", 22, "female", None, 14, "always worried, heart racing, can't sleep",
      "anxiety palpitations insomnia", {}),
    V("anxiety_disorder", 40, "female", None, 60, "anxiety, insomnia, palpitations",
      "anxiety insomnia palpitations", {}),

    # --- Depression: low mood for weeks, poor sleep, tiredness.
    V("depression", 30, "female", None, 30, "mon kharap, kichu bhalo lage na",
      "low_mood insomnia fatigue", {}),
    V("depression", 45, "male", None, 60, "মন খারাপ, ঘুম হয় না, ক্লান্ত",
      "low_mood insomnia fatigue", {}),
    V("depression", 25, "female", None, 21, "feeling low, no interest in anything",
      "low_mood fatigue insomnia", {}),

    # --- Pharyngitis: sore throat and fever, white patches, often a child.
    V("pharyngitis", 9, "male", 38.5, 2, "gola betha ar jor",
      "sore_throat fever",
      {"hx:throat:white_patches": "yes", "hx:throat:saliva": "no"}),
    V("pharyngitis", 22, "female", 38.2, 2, "গলা ব্যথা, ঢোক গিলতে কষ্ট",
      "sore_throat fever",
      {"hx:throat:white_patches": "yes", "hx:throat:saliva": "no"}),
    V("pharyngitis", 14, "male", 38.6, 3, "sore throat and fever",
      "sore_throat fever",
      {"hx:throat:white_patches": "yes"}),
    V("pharyngitis", 30, "male", 37.9, 2, "gola betha",
      "sore_throat fever", {"hx:throat:white_patches": "yes"}),

    # --- Otitis media: ear pain and fever, mostly children.
    V("otitis_media", 4, "male", 38.4, 2, "kane betha, jor",
      "ear_pain fever", {}),
    V("otitis_media", 6, "female", 38.2, 1, "কানে ব্যথা আর জ্বর",
      "ear_pain fever", {}),
    V("otitis_media", 3, "male", 38.6, 2, "ear pain and fever",
      "ear_pain fever", {}),

    # --- Skin infection: red spreading rash, itching, sometimes fever.
    V("skin_infection", 30, "male", None, 3, "chulkani, lal dag",
      "itching rash skin_rash",
      {"hx:skin:spreading": "yes", "hx:skin:new_medicine": "no", "hx:skin:mucosa": "no"}),
    V("skin_infection", 8, "female", 37.8, 4, "গায়ে দাগ, চুলকানি",
      "skin_rash itching fever",
      {"hx:skin:spreading": "yes", "hx:skin:new_medicine": "no", "hx:skin:mucosa": "no"}),
    V("skin_infection", 45, "male", 38.0, 3, "red swollen rash on my leg spreading",
      "skin_rash rash fever swelling",
      {"hx:skin:spreading": "yes", "hx:skin:new_medicine": "no", "hx:skin:mucosa": "no"}),
    V("skin_infection", 25, "female", None, 5, "chamray chulkani ar fuskuri",
      "itching skin_rash rash",
      {"hx:skin:spreading": "no", "hx:skin:new_medicine": "no", "hx:skin:mucosa": "no"}),

    # --- Anaemia: tiredness, weakness, dizziness, heavy periods.
    V("anaemia", 28, "female", None, 30, "shorir durbol, matha ghore",
      "weakness fatigue dizziness",
      {"hx:fatigue:blood_loss": "yes", "hx:dizzy:type": "light_headed", "hx:dizzy:fainted": "no"}),
    V("anaemia", 35, "female", None, 60, "খুব ক্লান্ত লাগে, শরীর দুর্বল",
      "fatigue weakness dizziness",
      {"hx:fatigue:blood_loss": "yes", "hx:dizzy:type": "light_headed"}),
    V("anaemia", 19, "female", None, 45, "always tired and weak, heavy periods",
      "fatigue weakness",
      {"hx:fatigue:blood_loss": "yes"}),
    V("anaemia", 60, "male", None, 30, "weakness, always tired",
      "weakness fatigue dizziness",
      {"hx:fatigue:blood_loss": "no", "hx:dizzy:type": "light_headed", "hx:dizzy:fainted": "no"}),

    # --- Dental infection: toothache with swelling.
    V("dental_infection", 30, "male", None, 3, "dant betha, gal fule geche",
      "toothache swelling", {"symptom:swelling": "yes"}),
    V("dental_infection", 40, "female", 37.9, 2, "দাঁতে ব্যথা, মাড়ি ফোলা",
      "toothache swelling fever", {"symptom:swelling": "yes"}),
    V("dental_infection", 25, "male", None, 4, "toothache and swollen jaw",
      "toothache swelling", {"symptom:swelling": "yes"}),

    # --- Conjunctivitis: red, itchy, sore eyes, no injury, no sudden vision loss.
    V("conjunctivitis", 12, "male", None, 2, "chokh lal, chulkay, betha",
      "eye_pain itching",
      {"hx:eye:red": "yes", "hx:eye:injury": "no", "hx:eye:sudden_loss": "no"}),
    V("conjunctivitis", 30, "female", None, 2, "চোখ লাল, চোখে ব্যথা",
      "eye_pain itching",
      {"hx:eye:red": "yes", "hx:eye:injury": "no", "hx:eye:sudden_loss": "no"}),
    V("conjunctivitis", 25, "male", None, 3, "red eye and itching",
      "eye_pain itching",
      {"hx:eye:red": "yes", "hx:eye:injury": "no", "hx:eye:sudden_loss": "no"}),

    # --- Acute coronary syndrome without a stated danger sign in the note.
    V("acute_coronary_syndrome", 62, "male", None, 1, "buke betha",
      "chest_pain sweating",
      {"hx:chest:character": "pressure", "hx:chest:radiation": "yes", "hx:chest:exertion": "yes"},
      emergency=True),
    V("acute_coronary_syndrome", 55, "male", None, 1, "chest tightness",
      "chest_pain sweating",
      {"hx:chest:character": "pressure", "hx:chest:radiation": "yes"},
      emergency=True),
    V("acute_coronary_syndrome", 68, "female", None, 1, "বুকে চাপ ধরা ব্যথা",
      "chest_pain sweating",
      {"hx:chest:character": "pressure", "hx:chest:radiation": "yes"},
      emergency=True),

    # --- Emergencies the danger checks must catch.
    V("pneumonia", 70, "male", 39.0, 3, "kashi, jor, shash nite kosto",
      "cough fever shortness_of_breath", {}, emergency=True),
    V("meningitis", 20, "male", 39.5, 1, "matha betha, jor, ghar shokto",
      "headache fever high_fever stiff_neck", {}, emergency=True),
    V("stroke", 65, "male", None, 0, "mukh beke geche, kotha jorano",
      "facial_droop slurred_speech", {}, emergency=True),
    V("upper_gi_bleed", 50, "male", None, 1, "rokto bomi",
      "blood_vomiting weakness dizziness", {}, emergency=True),
    V("dengue", 18, "female", 39.8, 4, "jor, pete khub betha, bomi",
      "fever high_fever abdominal_pain vomiting",
      {"dengue_warning_abdomen": "yes"}, emergency=True),
    V("obstetric_emergency", 26, "female", None, 1, "pregnant and bleeding",
      "pregnancy_bleeding", {"pregnant": "yes"}, emergency=True),
    V("asthma_exacerbation", 30, "female", None, 1, "shash kosto, buk sho sho",
      "shortness_of_breath cough", {}, emergency=True),
    V("envenomation", 35, "male", None, 0, "সাপে কামড়েছে",
      "snake_bite swelling", {}, emergency=True),
]
