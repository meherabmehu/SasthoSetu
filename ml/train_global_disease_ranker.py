"""Train a broad discovery ranker; never use it to override safety triage."""
from pathlib import Path
import json, joblib, pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.pipeline import Pipeline

ROOT=Path(__file__).resolve().parents[1]; DATA=ROOT/'data/triage/global_disease_augmented.csv'; ART=ROOT/'backend/app/ai/artifacts'
def main():
    df=pd.read_csv(DATA); split=df.index%10; train=df[split<8]; test=df[split>=8]
    model=Pipeline([('tfidf',TfidfVectorizer(analyzer='char_wb',ngram_range=(2,5),min_df=2)),('clf',LogisticRegression(max_iter=1200,class_weight='balanced',random_state=42))])
    model.fit(train.text,train.label); pred=model.predict(test.text); metrics={'diseases':int(df.label.nunique()),'rows':len(df),'macro_f1':round(float(f1_score(test.label,pred,average='macro')),4),'role':'discovery_only','synthetic':True}
    ART.mkdir(parents=True,exist_ok=True); joblib.dump(model,ART/'global_disease_ranker.joblib'); (ART/'global_disease_ranker_metrics.json').write_text(json.dumps(metrics,indent=2)); print(metrics)
if __name__=='__main__': main()
