"""Create synthetic question-answer training rows from the disease corpus.

The rows teach ranking and language variation; the runtime still applies the
audited safety priority order before any learned ranking signal.
"""
from __future__ import annotations
import csv, random
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'data/real/bangla_disease_symptoms.csv'
OUT=ROOT/'data/triage/global_question_dataset.csv'
SEED=20261209
Q_TEMPLATES={
    'bn': ['আপনার কি {symptom} আছে?', '{symptom} কতদিন ধরে হচ্ছে?', '{symptom} কি বাড়ছে?'],
    'bl': ['apnar ki {symptom} ache?', '{symptom} koto din dhore?', '{symptom} ki barche?'],
    'en': ['Do you have {symptom}?', 'How long have you had {symptom}?', 'Is the {symptom} getting worse?'],
}
YES={'bn':'হ্যাঁ','bl':'yes ache','en':'yes'}; NO={'bn':'না','bl':'nai','en':'no'}

def translit(s):
    return s.replace('া','a').replace('ি','i').replace('ী','i').replace('ু','u').replace('ে','e').replace('ো','o').replace('ং','ng')

def main():
    rng=random.Random(SEED); grouped={}
    with SOURCE.open(encoding='utf-8',newline='') as f:
        for row in csv.DictReader(f): grouped.setdefault(row['disease_bn'],set()).update(row['symptoms_bn'].split('|'))
    rows=[]
    for disease,symptoms in grouped.items():
        for symptom in symptoms:
            for lang in ('bn','bl','en'):
                for template in Q_TEMPLATES[lang]:
                    shown=symptom if lang=='bn' else translit(symptom)
                    rows.append({'disease':disease,'symptom':symptom,'language':lang,'question':template.format(symptom=shown),'positive_answer':YES[lang],'negative_answer':NO[lang],'synthetic':'true'})
    rng.shuffle(rows); OUT.parent.mkdir(parents=True,exist_ok=True)
    with OUT.open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0].keys()); writer.writeheader(); writer.writerows(rows)
    print(f'diseases={len(grouped)} rows={len(rows)} -> {OUT}')
if __name__=='__main__': main()
